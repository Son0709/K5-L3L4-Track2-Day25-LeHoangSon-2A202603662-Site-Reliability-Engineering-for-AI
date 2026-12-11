# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Lê Hoàng Sơn · MSSV: 2A202603662 · Máy đo (CPU, số lõi, OS, Python): Intel Core i5-11400H @ 2,70 GHz (6 lõi / 12 luồng), Windows 11 Home Single Language, Python 3.12.

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.

## Phần A: SLI, SLO và baseline
 
**A1.** SLI đã chọn và lý do tách TTFT/TPOT:
 
Tôi chọn ba SLI cho dịch vụ chat: (1) **availability** = tỉ lệ request trả về 200; (2) **TTFT p95** = thời gian từ lúc gateway nhận request đến token đầu tiên (đã gồm xếp hàng, retry, backoff); (3) **TPOT** = thời gian trung bình giữa các token sau token đầu.
 
Tách TTFT và TPOT vì hai số này đo hai trải nghiệm khác nhau và do hai nguyên nhân khác nhau. Trong `results/baseline.requests.jsonl`, dòng đầu có `ttft_ms` = 157 nhưng `total_ms` = 422. Phần chênh 265 ms chính là thời gian sinh 31 token còn lại (31 × `tpot_ms` 8,55 ≈ 265). Khách chờ 3 s mới thấy chữ đầu tiên sẽ nghĩ dịch vụ đang treo; khách thấy chữ sau 0,2 s rồi nhận đủ câu trả lời trong 3 s thì thấy dịch vụ phản hồi nhanh dù tổng thời gian như nhau. TTFT bị ảnh hưởng bởi hàng đợi, rate limit, retry; TPOT bị ảnh hưởng bởi tải sinh token của mô hình. Gộp thành một số tổng thời gian sẽ che mất cái nào đang hỏng.
 
SLO của lab gồm hai mục tiêu riêng nên tôi tách thành hai SLI độc lập: **availability** (tỉ lệ request trả 200, mục tiêu 0,99) và **latency** (TTFT p95 ≤ 800 ms). Error budget ở A3 tính **từ SLI availability**: chỉ request lỗi (không phải 200) mới tiêu budget. Request trả 200 nhưng chậm hơn 800 ms không tiêu budget availability; nó được theo dõi bằng SLO latency riêng. `success_rate` đo availability, còn `good_rate` đòi hỏi vừa thành công vừa TTFT trong ngưỡng, nên là cái nhìn gộp của cả hai SLI. Hai số này chỉ khác nhau khi có request thành công nhưng chậm; ở baseline cả hai đều bằng 1,0 (137/137) nên chưa phân biệt được, chúng sẽ tách nhau ở các kịch bản chaos.
 
Về `submission/slo.json`, tôi **giữ nguyên** `ttft_p95_ms` = 800 và `availability` = 0,99. Lý do kỹ thuật: một lần đo ở tải thấp (8 req/s, không chaos, 137 mẫu) chưa đủ để siết ngưỡng, vì p95 chỉ dựa trên khoảng 7 điểm và chưa thấy hành vi dưới chaos; siết theo con số này dễ khiến SLO bị phá bởi nhiễu chứ không phải lỗi thật. Ngoài ra p95 = 172 ms thấp hơn 800 ms rất nhiều nên không có nhu cầu nới, và rubric cũng không cho phép nới.
 
**A2.** p95 TTFT tự tính và so với `results/baseline.json`:
 
Tôi đọc 137 giá trị `ttft_ms` từ `results/baseline.requests.jsonl`, sắp xếp, rồi lấy `s[min(n-1, int(0.95*n))]` đúng như `pct()` ở `vlab/gateway.py:41-45`. Với n = 137, `int(0.95 × 137) = int(130,15) = 130`, tức phần tử thứ 131 trong dãy tăng dần, ra **172,0 ms**, khớp với p95 trong `results/baseline.json`. Tính tương tự: p50 = 125,0 ms, p99 = 265,0 ms.
 
Hai thư viện cho số hơi khác vì dùng quy ước vị trí phân vị khác: `numpy.percentile` (nội suy tuyến tính, vị trí 0,95 × 136 = 129,2) ra 160,0 ms; `statistics.quantiles` (mặc định) ra 173,6 ms. `pct()` của gateway không nội suy mà lấy thẳng một phần tử, và vì TTFT của mock nhận các giá trị rời rạc (93, 94, 109, 110, 125, 140, 141, 156, 157, 172, …) nên chỉ cần lệch một chỉ số là nhảy sang bậc khác. Cả ba đều ≪ 800 ms nên kết luận `meets_slo = true` không đổi.
 
Lưu ý độ tin cậy: p95 của 137 mẫu chỉ dựa trên khoảng 7 điểm ở đuôi (172 và 6 giá trị lớn hơn: 188, 203, 203, 234, 265, 297), nên rất nhạy với vài request chậm. Tuy vậy `meets_slo` vẫn đúng ngay cả khi p95 nhảy sang điểm lớn nhất (297 ms), vì khoảng cách tới 800 ms vẫn rất lớn. Muốn tin hơn cần chạy dài hơn hoặc lặp nhiều lần.
 
**A3.** Error budget 30 ngày (phút, số request lỗi ở 300 req/phút):
 
Với SLO availability 0,99, budget là 1% của 30 ngày: 30 × 24 × 60 × 0,01 = **432 phút** (khớp con số 432 trong GUIDE).
 
Đổi sang số request ở 300 req/phút, theo hai cách:
- Theo phút lỗi hoàn toàn: 432 phút × 300 = **129.600 request lỗi**.
- Theo 1% tổng request: 30 ngày có 43.200 phút × 300 = 12.960.000 request; 1% là **129.600**.
 
Hai cách ra cùng một số vì giả định tải cố định 300 req/phút và một "phút lỗi" là lỗi 100% request. Nếu tải thay đổi theo giờ hoặc lỗi chỉ xảy ra một phần, hai cách sẽ lệch nhau; khi đó đếm theo request mới phản ánh đúng số người dùng bị ảnh hưởng.

## Phần B: Resilience dưới chaos

**B1.** Bảng trước/sau theo từng hook:

| Thay đổi | errors: success / p95 / amp | outage: success / p95 / amp | ratelimit: success / p95 / amp |
|---|---|---|---|
| starter (`results/before/chaos.json`) | _(điền)_ | _(điền)_ | _(điền)_ |
| _(điền)_ | _(điền)_ | _(điền)_ | _(điền)_ |

**B2.** Status được retry và lý do: _(điền)_

**B3.** Đánh đổi `retry-after` với TTFT ở `ratelimit`: _(điền)_

## Phần C: Công bằng giữa tenant và load shedding

**C1.** Cách chọn `tenant_rate_per_s`, `tenant_burst`: _(điền)_

**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau: _(điền)_

**C3.** Token bucket khi có nhiều replica và bản production: _(điền)_

## Phần D: Capacity, đầu gối, Little's law

**D1.** Đầu gối trước và sau, goodput theo offered: _(điền)_

**D2.** Kiểm Little's law: _(điền)_

**D3.** Số replica cho 60 req/s và giả định: _(điền)_

## Phần E: Cảnh báo, runbook, postmortem

**E1.** Ngưỡng và % budget mỗi rule: _(điền)_

**E2.** Runbook cảnh báo page nhanh: _(điền)_

**E3.** Postmortem sự cố `fast_burn` (≤ 1 trang): _(điền)_

## Ghi chú dùng AI

_(điền)_
