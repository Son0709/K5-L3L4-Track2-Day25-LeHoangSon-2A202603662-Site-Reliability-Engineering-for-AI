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
| starter (`results/before/chaos.json`) | 0,7681 / 172 ms / ×1,0 | 0,0 / không có / ×1,0 | 0,8395 / 188 ms / ×1,0 |
| `is_retryable` = {429, 502, 503, 504} + `max_attempts` = 3 (`results/step1_retry/chaos.json`) | 0,9855 / 172 ms / ×1,275 | 0,0 / không có / ×3,0 | 0,8519 / 203 ms / ×1,333 |
| `backoff_delay`: full jitter (cửa sổ 0,1 s / 0,2 s), 429 chờ U(0,15; 0,3) s (`results/step2_backoff/chaos.json`) | 1,0 / 297 ms / ×1,29 | 0,0 / không có / ×3,0 | 0,8642 / 282 ms / ×1,358 |
| `CircuitBreaker` ba trạng thái, ngưỡng 5 lỗi liên tiếp, `reset_s` = 2 s, một probe ở half-open (`results/step3_breaker/chaos.json`) | 1,0 / 266 ms / ×1,29 | 0,0 / không có / ×0,304 (21 lượt gọi, trước đó 207) | 0,8272 / 391 ms / ×1,21 |
| `fallback_model` = `fallback-small` (`results/step4_fallback/chaos.json`) | 1,0 / 281 ms / ×1,29 | 1,0 / 250 ms / ×1,304 (`fallback_share` = 1,0) | 0,8272 / 375 ms / ×1,272 (`fallback_share` = 0,0149) |

**B2.** Status được retry và lý do: 

Tôi retry 429, 502, 503, 504 và không retry các 4xx còn lại (400, 401, 403…). Các 4xx trừ 429 là lỗi do chính request hoặc thông tin xác thực, nên gửi lại cùng nội dung cho cùng kết quả. Retry không có ích mà còn có hại: với `max_attempts` = 3, mỗi request 400 tốn thêm hai lượt gọi vô ích và làm tăng amplification; với 401 lặp lại thì ngoài lãng phí còn có thể kích hoạt chống brute-force hoặc khoá tài khoản ở provider thật. Trong lab, 400 là model không tồn tại, còn 401 không bao giờ tới hook vì gateway trả trước khi gọi provider (`vlab/gateway.py:122-124`). 429 retry được vì bucket ITPM nạp lại theo thời gian, nhưng chỉ có ích khi đợi đủ, nên phần chờ do `backoff_delay` chịu trách nhiệm. 503 do `error_rate` ngẫu nhiên thì lần sau có thể thành công; 503 do model sập thì retry vô ích, và đó là việc của circuit breaker. 502 (stream 200 nhưng không có token) là lỗi tạm và client chưa nhận gì nên retry an toàn. 504 nghĩa là gateway không biết provider đã xử lý xong chưa. Với chat completion thì retry không gây tác dụng phụ trong lab, nhưng ngoài lab có thể bị tính tiền token hai lần hoặc chạy tool hai lần, nên cần idempotency key.
 
Mock provider không bao giờ trả 500 nên tôi không đưa 500 vào `RETRYABLE` và không có số đo nào cho nó. Với provider thật, tôi sẽ thêm 500 (và các mã quá tải như 529) vì lỗi server thường là tạm thời. Rủi ro là "poison request" gây 500 lặp lại, nên phải giới hạn bằng `max_attempts` và circuit breaker.

**B3.** Đánh đổi `retry-after` với TTFT ở `ratelimit`: Provider luôn làm tròn `retry-after` lên ít nhất 1 s (`vlab/provider.py:162`), trong khi thời gian bucket cần nạp thật chỉ khoảng 72 token ÷ 250 token/s ≈ 0,29 s (ITPM 15.000/phút). Chờ đủ `retry-after` làm TTFT của request đó từ 1.000 ms trở lên, vượt SLO 800 ms, nên request thành công nhưng không còn "tốt". Tôi coi `retry-after` là cận trên, kẹp vào 0,3 s với jitter trong [0,15; 0,3] s. Từng lần riêng lẻ có khoảng 8% khả năng chờ đủ 0,288 s; tổng hai lần retry (≥ 0,3 s) mới phủ được thời gian nạp. Trường hợp xấu nhất chờ 0,6 s cộng TTFT phục vụ tối đa khoảng 0,16 s là khoảng 0,76 s, sát SLO. Tôi đã đo cả hai hướng trên cùng kịch bản `ratelimit` (cùng seed, cùng policy khác duy nhất nhánh 429: chờ đúng `retry_after_s` thay cho U(0,15; 0,3) s; kết quả ở `results/b3_wait_full/chaos.json`):

| Nhánh 429 | success | good_rate | p95 TTFT | p99 TTFT | amplification | fallback_share | số request TTFT > 800 ms |
|---|---|---|---|---|---|---|---|
| kẹp 0,3 s, có jitter (`results/step4_fallback/chaos.json`) | 0,8272 (67/81) | 0,8272 | 375 ms | 407 ms | ×1,272 | 0,0149 | 0 |
| chờ đủ `retry-after` (`results/b3_wait_full/chaos.json`) | 0,9383 (76/81) | 0,7901 | 2078 ms | 4078 ms | ×1,457 | 0,1053 | 12 |

Chờ đủ `retry-after` cứu thêm 9 request (success 0,8272 → 0,9383) vì trong 1 s bucket nạp thêm khoảng 250 token ≈ 3 request, nhưng chi phí là TTFT: 12 request thành công có TTFT trên 800 ms (cao nhất 4078 ms), nên `good_rate` giảm xuống 0,7901, thấp hơn bản kẹp 0,3 s (0,8272), và p95 = 2078 ms vượt SLO 800 ms. Tôi chọn kẹp 0,3 s: với SLO TTFT p95 ≤ 800 ms, một request thành công nhưng chậm không còn được tính là tốt, và bản chờ đủ làm hỏng chính SLO latency. Cái giá là mất 9 request thành công (và dùng 6 lượt gọi tối đa cho một số request), nên nếu sản phẩm chấp nhận chậm thì có thể chọn hướng ngược lại.
 
Giới hạn thật của kịch bản này không nằm ở backoff mà ở dung lượng bucket: trong 10 s bucket cho qua khoảng 2.500 + 250 × 10 = 5.000 token ≈ 69,4 request trên tổng 81 request. Số đo thực là 68 request thành công ở starter (0,8395, `results/before/chaos.json`), 69 ở bước 1 (0,8519, `results/step1_retry/chaos.json`) và 70 ở bước 2 (0,8642, `results/step2_backoff/chaos.json`). Starter chưa chạm trần, và bước 2 vượt 69 vì các lần retry kéo dài thời gian xử lý thêm khoảng 0,6 s, đủ để bucket nạp thêm khoảng 150 token ≈ 2 request cho các request đến cuối cửa sổ. Vậy với các bản chờ ngắn (≤ 0,3 s mỗi lần), success của kịch bản này nằm trong khoảng 68–71 request (≈ 0,84–0,88): retry chỉ dời thời điểm request được phục vụ, không tạo thêm dung lượng đáng kể. Chờ càng lâu thì bucket nạp thêm càng nhiều: bản chờ đủ `retry-after` đạt 76/81 (0,9383, `results/b3_wait_full/chaos.json`), nhưng bằng cách đổi thời gian lấy dung lượng và phá SLO TTFT như bảng trên. Breaker còn làm giảm success xuống 0,8272 (67/81) vì từ chối request trong lúc mở trong khi bucket vẫn nạp token (`results/step3_breaker/chaos.json`). Ngoài ra `record()` không phân biệt 429 với 503, và breaker chung cho mọi tenant (`vlab/gateway.py:71-76`), nên 429 của một tenant có thể làm breaker mở và chặn cả tenant khác; hạn chế này được xử lý ở Phần C.

## Phần C: Công bằng giữa tenant và load shedding
 
**C1.** Cách chọn `tenant_rate_per_s`, `tenant_burst`:
 
Công suất provider khoảng 6 slot ÷ 0,376 s ≈ 16 req/s. `shop` cần 5 req/s nên tôi đặt `tenant_rate_per_s` = 6,0 (dư khoảng 20%). Với `shop` 5 req/s và `noisy` bị chặn ở 6 req/s, tổng tải được nhận khoảng 11 req/s, thấp hơn công suất nên không có hàng đợi. `tenant_burst` = 10 (khoảng 1,7 s ở mức 6 req/s) để tenant hợp lệ chịu được dao động tải. Quota riêng từng tenant không bảo đảm tổng nằm trong công suất: nếu cả bốn tenant cùng chạm quota thì 4 × 6 = 24 req/s > 16, nên cần load shedding làm lớp thứ hai. Đây là suy luận, không có số đo: kịch bản `fairness` chỉ có hai tenant hoạt động nên chưa kiểm tra được trường hợp bốn tenant cùng chạm quota. Đánh đổi của `burst` (giả thuyết, chưa kiểm chứng bằng log): bucket khởi tạo đầy nên `noisy` xả ngay 10 request, và ở giây đầu `inflight` có thể chạm `max_inflight` = 14, có thể là lý do 2 request bị shed (xem C2). Giảm `burst` giảm hiện tượng này nhưng làm tenant hợp lệ chịu dao động kém hơn; tăng `max_inflight` lên 16 thì chỉ còn khoảng 20 ms dư so với SLO 800 ms theo tính Little.
 
**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau:
 
| Cấu hình | shop good_rate | shop p95 | noisy good_rate | status shop | status noisy |
|---|---|---|---|---|---|
| trước (`results/before/fairness.json`) | 0,1111 | 9985 ms | 0,0754 | 200×30, 503×6 | 200×263, 429×4, 503×38 |
| bucket 6/10 (`results/c_step1_bucket/fairness.json`) | 1,0 | 531 ms | 0,2262 | 200×36 | 200×69, 429×236 |
| bucket + shedding (`results/c_step2_shed/fairness.json`) | 0,9722 | 359 ms | 0,223 | 200×35, 503×1 | 200×68, 429×236, 503×1 |
 
**Bucket.** Bucket đưa `shop.good_rate` từ 0,1111 lên 1,0 vì tải thực giảm từ khoảng 35 xuống khoảng 11 req/s, dưới công suất 16 req/s, nên hàng đợi biến mất.
 
**Shedding.** Ở `fairness` shedding không cải thiện thêm. Nó kích hoạt 2 lần ngay giây đầu (request #17 và #18), có thể do burst đẩy `inflight` lên 14 (chưa kiểm chứng bằng log), và làm `shop` mất 1 request (1,0 xuống 0,9722) vì `should_shed` không biết tenant. Chênh lệch p95 (531 xuống 359 ms) dựa trên khoảng 2 điểm của 36 mẫu nên nằm trong nhiễu, không gán cho shedding. Lợi ích thật nằm ở Phần D: ở 28 req/s goodput còn 16,5 req/s khi có shedding so với 3,0 khi không có (`results/ramp.csv` so với `results/ramp_no_shed/ramp.csv`). Cơ chế: request xếp hàng vẫn giữ chỗ và thời gian chờ cộng thẳng vào TTFT (định luật Little), nên làm cả các request đến sau trượt SLO; trả 503 ngay giải phóng công suất cho những request còn kịp trong 800 ms. Ở dòng "trước", 293 request trả 200 nhưng 266 trong số đó có TTFT trên 800 ms, tức `success_rate` 0,86 nhưng hầu hết câu trả lời quá chậm để dùng (`results/before/fairness.requests.jsonl`).
 
**Breaker.** Ở dòng "trước", toàn bộ 44 request 503 (38 của `noisy`, 6 của `shop`) có `reason` = `breaker_open` và `attempts` = 0, tức bị circuit breaker từ chối mà không gọi provider. Breaker dùng chung cho mọi tenant nên 6 request của `shop` bị chặn oan vì `noisy` làm provider quá tải; đây là bằng chứng đo được cho hạn chế đã nêu ở B3.
 
**C3.** Token bucket khi có nhiều replica và bản production:
 
Bucket trong bộ nhớ là cục bộ từng replica. Nếu chạy 3 replica, mỗi cái cho phép rate 6 và burst 10 thì quota thực của một tenant là khoảng 18 req/s và burst 30, gấp 3 lần ý định, và `noisy` cộng `shop` (18 + 5 = 23 req/s) lại vượt công suất 16 req/s. Cách đơn giản là chia quota cho số replica (rate 2 mỗi cái), nhưng khi cân bằng tải lệch thì tenant bị chặn oan. Bản production cần bộ đếm dùng chung, ví dụ Redis với script Lua để "nạp, so sánh, trừ" chạy nguyên tử, hoặc định tuyến cố định mỗi tenant về một replica. Cần quyết định hành vi khi Redis lỗi (fail-open hay fail-closed, hoặc rơi về bucket cục bộ). Provider giới hạn theo token đầu vào mỗi phút (ITPM) chứ không theo số request, nên production nên giới hạn theo token thay vì chỉ theo req/s, vì một request lớn tốn nhiều quota hơn nhiều request nhỏ.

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
