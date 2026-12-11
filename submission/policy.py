"""Gateway reliability policy — THIS is the file you edit (Parts B and C).

The frozen gateway (vlab/gateway.py) imports this module and calls the hooks
below on every request. The starter version runs, but it is naive on purpose:
no retry, no circuit breaker, no per-tenant limit, no load shedding. Measure
it first (`make baseline`, `make chaos`), then improve one hook at a time and
measure again. Keep every change you can justify with a number.

Rules: standard library only; do not import from vlab/; keep hook signatures.
"""
from __future__ import annotations

import random
import threading
import time

# --------------------------------------------------------------------------
# Tunables. The lab reads these; justify each value in REPORT.md.
# --------------------------------------------------------------------------
CONFIG = {
    "primary_model": "main-large",
    "fallback_model": "fallback-small",          # e.g. "fallback-small"; None = no fallback
    "max_attempts": 3,               # total tries per model (1 = no retry)
    "request_timeout_s": 10.0,       # per provider call
    "max_inflight": 14,            # gateway concurrency cap (C)
    "tenant_rate_per_s": 10.0,
    "tenant_burst": 12,           # token-bucket capacity per tenant (C)
    "breaker_failure_threshold": 5,  # consecutive failures that open the breaker (B)
    "breaker_reset_s": 2.0,          # how long the breaker stays open (B)
}


# --------------------------------------------------------------------------
# B1 · Backoff: exponential, full jitter, có trần. Ngân sách chờ được tính từ SLO TTFT 800 ms.
BACKOFF_BASE_S = 0.05
BACKOFF_CAP_S = 0.2          # lỗi tạm (503/502/504): không có retry-after
RETRY_AFTER_CAP_S = 0.3      # 429: thời gian nạp thật ~0.29 s khi ITPM 15k và bucket cạn; từng lần chờ U(0.15, 0.3) chưa đủ, tổng hai lần retry (>= 0.3 s) mới phủ được


def backoff_delay(attempt: int, retry_after_s: float | None, rng: random.Random) -> float:
    if retry_after_s is None:
        window = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(1, attempt)))
        return rng.uniform(0.0, window)                    # full jitter
    # 429: provider làm tròn retry-after lên >= 1 s nên nó chỉ là CẬN TRÊN, không phải thời gian
    # cần thật. Chờ ngẫu nhiên trong [ceiling/2, ceiling] để vẫn rải các retry.
    ceiling = min(retry_after_s, RETRY_AFTER_CAP_S)
    return rng.uniform(ceiling / 2, ceiling)


# Chỉ retry lỗi tạm thời. Lý do từng status nằm trong comment.
RETRYABLE = frozenset({
    429,  # ITPM: bucket nạp lại theo thời gian, nhưng chỉ có ích nếu đợi đủ (xem backoff_delay)
    502,  # stream 200 nhưng không có token: client chưa nhận gì nên retry an toàn
    503,  # error_rate ngẫu nhiên thì retry có ích; outage thì vô ích (breaker xử lý, không phải hook này)
    504,  # timeout: gateway KHÔNG biết provider đã xử lý xong chưa. Chat completion không có
          # tác dụng phụ nên retry an toàn về dữ liệu, nhưng có thể bị tính tiền token hai lần;
          # nếu request kèm tool call hoặc ghi dữ liệu thì có thể chạy tool hai lần, nên cần idempotency key.
})
# Không retry: 400 (model không tồn tại, gửi lại y hệt vẫn 400), 401 (gateway trả trước khi
# gọi provider nên không bao giờ tới hook này), 200 (đã thành công).


def is_retryable(status: int) -> bool:
    """Which provider statuses are worth retrying? Only transient ones: 429, 502, 503, 504."""
    return status in RETRYABLE


# --------------------------------------------------------------------------
# B2 · Circuit breaker. Một lock bảo vệ mọi trạng thái vì nhiều thread gọi đồng thời.
# Probe quá hạn nếu lần gọi đầu tiên của nó chưa gọi record() sau 1,5 lần timeout của một lượt gọi provider.
PROBE_STALE_S = 1.5 * CONFIG["request_timeout_s"]


class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_s: float):
        self.failure_threshold = failure_threshold
        self.reset_s = reset_s
        self.state = "closed"
        self._lock = threading.Lock()
        self._fails = 0              # số lỗi liên tiếp khi closed
        self._opened_at = 0.0
        self._probe_started = None   # None = chưa có probe đang chạy

    def allow(self) -> bool:
        with self._lock:
            if self.state == "closed":
                return True
            t = now()
            if self.state == "open":
                if t - self._opened_at < self.reset_s:
                    return False
                self.state = "half_open"          # hết reset_s: cho ĐÚNG MỘT probe qua
                self._probe_started = t
                return True
            # half_open: đã có probe đang chạy thì chặn, trừ khi probe quá hạn
            if self._probe_started is not None and t - self._probe_started < PROBE_STALE_S:
                return False
            self._probe_started = t
            return True

    def record(self, success: bool) -> None:
        with self._lock:
            if self.state == "closed":
                if success:
                    self._fails = 0                # thành công chen giữa xóa chuỗi lỗi
                else:
                    self._fails += 1
                    if self._fails >= self.failure_threshold:
                        self.state, self._opened_at = "open", now()
            elif self.state == "half_open":
                self._probe_started = None
                if success:
                    self.state, self._fails = "closed", 0
                else:
                    self.state, self._opened_at = "open", now()   # đồng hồ reset_s chạy lại
            # state == "open": bỏ qua kết quả muộn của request đã vào trước khi mở


# --------------------------------------------------------------------------
# C1 · Per-tenant token bucket
# --------------------------------------------------------------------------
class TokenBucket:
    def __init__(self, rate_per_s: float, burst: int):
        self.rate_per_s = rate_per_s
        self.burst = burst
        self.lock = threading.Lock()
        self._tokens = float(burst)   # bắt đầu đầy: tenant hợp lệ không bị chặn ở giây đầu
        self._last = now()

    def allow(self) -> bool:
        with self.lock:               # nạp, so sánh, trừ: một khối nguyên tử
            t = now()
            self._tokens = min(float(self.burst), self._tokens + (t - self._last) * self.rate_per_s)
            self._last = t
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False              # từ chối thì KHÔNG trừ token


# --------------------------------------------------------------------------
# C2 · Admission control / load shedding
# --------------------------------------------------------------------------
SLOTS = 6            # decode slot của main-large (provider.py:32)
P95_SHED_MS = 800.0  # bằng SLO TTFT


def should_shed(inflight: int, recent_p95_ttft_ms: float | None) -> bool:
    if inflight >= CONFIG["max_inflight"]:           # tín hiệu chính, tức thời
        return True
    if (recent_p95_ttft_ms is not None               # chưa đủ 20 mẫu thì bỏ qua
            and recent_p95_ttft_ms > P95_SHED_MS
            and inflight > SLOTS):                   # có hàng đợi thật sự mới shed theo trễ
        return True
    return False


def now() -> float:
    return time.monotonic()
