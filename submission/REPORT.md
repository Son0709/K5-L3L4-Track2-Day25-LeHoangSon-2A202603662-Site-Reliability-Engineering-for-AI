# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Lê Hoàng Sơn · MSSV: 2A202603662 · Máy đo (CPU, số lõi, OS, Python): Intel Core i5-11400H @ 2,70 GHz (6 lõi / 12 luồng), Windows 11 Home Single Language, Python 3.12.

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.

## Phần A: SLI, SLO và baseline
 
**A1.** SLI đã chọn và lý do tách TTFT/TPOT:
 
Tôi chọn ba SLI cho dịch vụ chat: (1) **availability** = tỉ lệ request trả về 200; (2) **TTFT p95** = thời gian từ lúc gateway nhận request đến token đầu tiên (đã gồm xếp hàng, retry, backoff); (3) **TPOT** = thời gian trung bình giữa các token sau token đầu.
 
Tách TTFT và TPOT vì hai số này đo hai trải nghiệm khác nhau và do hai nguyên nhân khác nhau. Trong `results/baseline.requests.jsonl`, dòng đầu có `ttft_ms` = 172 nhưng `total_ms` = 438. Phần chênh 266 ms chính là thời gian sinh 31 token còn lại (31 × `tpot_ms` 8,58 ≈ 266). Khách chờ 3 s mới thấy chữ đầu tiên sẽ nghĩ dịch vụ đang treo; khách thấy chữ sau 0,2 s rồi nhận đủ câu trả lời trong 3 s thì thấy dịch vụ phản hồi nhanh dù tổng thời gian như nhau. TTFT bị ảnh hưởng bởi hàng đợi, rate limit, retry; TPOT bị ảnh hưởng bởi tải sinh token của mô hình. Gộp thành một số tổng thời gian sẽ che mất cái nào đang hỏng.
 
SLO của lab gồm hai mục tiêu riêng nên tôi tách thành hai SLI độc lập: **availability** (tỉ lệ request trả 200, mục tiêu 0,99) và **latency** (TTFT p95 ≤ 800 ms). Error budget ở A3 tính **từ SLI availability**: chỉ request lỗi (không phải 200) mới tiêu budget. Request trả 200 nhưng chậm hơn 800 ms không tiêu budget availability; nó được theo dõi bằng SLO latency riêng. `success_rate` đo availability, còn `good_rate` đòi hỏi vừa thành công vừa TTFT trong ngưỡng, nên là cái nhìn gộp của cả hai SLI. Hai số này chỉ khác nhau khi có request thành công nhưng chậm; ở baseline cả hai đều bằng 1,0 (137/137) nên chưa phân biệt được, chúng sẽ tách nhau ở các kịch bản chaos.
 
Về `submission/slo.json`, tôi **giữ nguyên** `ttft_p95_ms` = 800 và `availability` = 0,99. Lý do kỹ thuật: một lần đo ở tải thấp (8 req/s, không chaos, 137 mẫu) chưa đủ để siết ngưỡng, vì p95 chỉ dựa trên khoảng 7 điểm và chưa thấy hành vi dưới chaos; siết theo con số này dễ khiến SLO bị phá bởi nhiễu chứ không phải lỗi thật. Ngoài ra p95 = 203 ms thấp hơn 800 ms rất nhiều nên không có nhu cầu nới, và rubric cũng không cho phép nới.
 
**A2.** p95 TTFT tự tính và so với `results/baseline.json`:
 
Tôi đọc 137 giá trị `ttft_ms` từ `results/baseline.requests.jsonl`, sắp xếp, rồi lấy `s[min(n-1, int(0.95*n))]` đúng như `pct()` ở `vlab/gateway.py:41-45`. Với n = 137, `int(0.95 × 137) = int(130,15) = 130`, tức phần tử thứ 131 trong dãy tăng dần, ra **203,0 ms**, khớp với p95 trong `results/baseline.json`. Tính tương tự: p50 = 125,0 ms, p99 = 297,0 ms.
 
Hai thư viện cho số hơi khác vì dùng quy ước vị trí phân vị khác: `numpy.percentile` (nội suy tuyến tính, vị trí 0,95 × 136 = 129,2) ra 191,0 ms; `statistics.quantiles` (mặc định) ra 204,6 ms. `pct()` của gateway không nội suy mà lấy thẳng một phần tử, và vì TTFT của mock nhận các giá trị rời rạc (93, 94, 109, 110, 125, 140, 141, 156, 157, 172, …) nên chỉ cần lệch một chỉ số là nhảy sang bậc khác. Cả ba đều ≪ 800 ms nên kết luận `meets_slo = true` không đổi.
 
Lưu ý độ tin cậy: p95 của 137 mẫu chỉ dựa trên khoảng 7 điểm ở đuôi (203 và 6 giá trị lớn hơn: 219, 219, 234, 234, 297, 328), nên rất nhạy với vài request chậm. Tuy vậy `meets_slo` vẫn đúng ngay cả khi p95 nhảy sang điểm lớn nhất (328 ms), vì khoảng cách tới 800 ms vẫn rất lớn. Muốn tin hơn cần chạy dài hơn hoặc lặp nhiều lần.
 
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
 
Công suất provider khoảng 6 slot ÷ 0,402 s ≈ 15 req/s (thời gian phục vụ đo ở D2). Lần đầu tôi chọn rate 6,0 / burst 10 chỉ từ kịch bản `fairness` (`shop` 5 req/s) và nó làm hỏng các kịch bản khác: baseline `success` còn 0,7007 và `meets_slo` = False vì 41/137 request bị `tenant_rate_limit`, errors và outage còn 0,942 vì 4/69 bị từ chối. Nguyên nhân là ở baseline `shop` gửi khoảng 137 ÷ 15 s ≈ 9,1 req/s, nhiều hơn rate 6. Bài học: rate phải lớn hơn tải hợp lệ lớn nhất của một tenant ở mọi kịch bản (baseline, chaos, `fairness`, ramp), không chỉ ở một kịch bản.
 
Sau đó tôi thử ba cấu hình trên bản sao `policy.py` (cùng seed, chạy `lab.py all`): rate 9 / burst 12 (`results/fix_rate9/`): baseline vẫn bị từ chối 2/137 request (#60 và #61, giữa lượt chạy), `success` 0,9854 và `meets_slo` = False, vì tải thực khoảng 9,1 req/s lớn hơn rate; rate 9,5 / burst 14 (`results/fix_r9.5_b14/`): baseline đạt nhưng `shop.good_rate` ở `fairness` còn 0,9444 (mất 2 request); rate 10 / burst 12 (`results/fix_r10.0_b12/`): baseline 137/137 và `shop.good_rate` 0,9722. Tôi chọn **rate 10,0 / burst 12** (cấu hình cuối trong `submission/policy.py`, kết quả cuối ở `results/`): rate cao hơn tải thực khoảng 9,1 req/s của baseline để cụm request dày cục bộ không vượt rate; burst chỉ vừa đủ hấp thụ cụm ngắn. Suy luận (chưa tách riêng bằng thí nghiệm): nâng rate hiệu quả hơn nâng burst cho dòng đến ngẫu nhiên, vì token không dùng bị chặn bởi burst, còn burst lớn làm `noisy` xả nhiều request cùng lúc ở giây đầu. Đánh đổi đã đo: `noisy` được nhận nhiều hơn (107 request thay vì 68 ở bucket 6/10) nên tổng tải `shop` 5 + `noisy` tối đa 10 = 15 req/s sát công suất, và `should_shed` phải bảo vệ; biên của `shop.good_rate` so với ngưỡng 0,9 chỉ còn khoảng 2 request (0,9722). Quota riêng từng tenant không bảo đảm tổng nằm trong công suất: nếu cả bốn tenant cùng chạm quota thì 4 × 10 = 40 req/s ≫ 15, nên cần load shedding làm lớp thứ hai. Đây là suy luận, không có số đo: `fairness` chỉ có hai tenant hoạt động. Đánh đổi của `burst` (giả thuyết, chưa kiểm chứng bằng log): bucket khởi tạo đầy nên `noisy` xả ngay vài chục request ở giây đầu, và `inflight` có thể chạm `max_inflight` = 14, có thể là lý do vài request bị shed (xem C2). Tăng `max_inflight` lên 16 thì chỉ còn khoảng 20 ms dư so với SLO 800 ms theo tính Little.
 
**C2.** 503 sớm so với xếp hàng, số `shop`/`noisy` trước và sau:
 
| Cấu hình | shop good_rate | shop p95 | noisy good_rate | status shop | status noisy |
|---|---|---|---|---|---|
| trước (`results/before/fairness.json`) | 0,1111 | 9985 ms | 0,0754 | 200×30, 503×6 | 200×263, 429×4, 503×38 |
| bucket 6/10 (`results/c_step1_bucket/fairness.json`) | 1,0 | 531 ms | 0,2262 | 200×36 | 200×69, 429×236 |
| bucket + shedding (`results/c_step2_shed/fairness.json`) | 0,9722 | 359 ms | 0,223 | 200×35, 503×1 | 200×68, 429×236, 503×1 |
| cuối: bucket 10/12 + shedding (`results/fairness.json`) | 0,9722 | 657 ms | 0,3508 | 200×35, 503×1 | 200×107, 429×194, 503×4 |
 
Hai dòng giữa dùng bucket 6/10, dòng cuối dùng 10/12 đã chọn ở C1: `noisy` được nhận 107 request thay vì 68 nhưng `shop.good_rate` vẫn 0,9722.
 
**Bucket.** Bucket đưa `shop.good_rate` từ 0,1111 lên 1,0 vì tải thực giảm từ khoảng 35 xuống khoảng 11 req/s, dưới công suất 16 req/s, nên hàng đợi biến mất.
 
**Shedding.** Ở `fairness` shedding không cải thiện thêm. Nó kích hoạt 2 lần ngay giây đầu (request #17 và #18), có thể do burst đẩy `inflight` lên 14 (chưa kiểm chứng bằng log), và làm `shop` mất 1 request (1,0 xuống 0,9722) vì `should_shed` không biết tenant. Chênh lệch p95 (531 xuống 359 ms) dựa trên khoảng 2 điểm của 36 mẫu nên nằm trong nhiễu, không gán cho shedding. Lợi ích thật nằm ở Phần D: ở 28 req/s goodput còn 16,83 req/s khi có shedding so với 3,17 khi không có (`results/ramp.csv` so với `results/ramp_no_shed/ramp.csv`, cùng bucket 10/12). Cơ chế: request xếp hàng vẫn giữ chỗ và thời gian chờ cộng thẳng vào TTFT (định luật Little), nên làm cả các request đến sau trượt SLO; trả 503 ngay giải phóng công suất cho những request còn kịp trong 800 ms. Ở dòng "trước", 293 request trả 200 nhưng 266 trong số đó có TTFT trên 800 ms, tức `success_rate` 0,86 nhưng hầu hết câu trả lời quá chậm để dùng (`results/before/fairness.requests.jsonl`).
 
**Breaker.** Ở dòng "trước", toàn bộ 44 request 503 (38 của `noisy`, 6 của `shop`) có `reason` = `breaker_open` và `attempts` = 0, tức bị circuit breaker từ chối mà không gọi provider. Breaker dùng chung cho mọi tenant nên 6 request của `shop` bị chặn oan vì `noisy` làm provider quá tải; đây là bằng chứng đo được cho hạn chế đã nêu ở B3.
 
**C3.** Token bucket khi có nhiều replica và bản production:
 
Bucket trong bộ nhớ là cục bộ từng replica. Nếu chạy 3 replica, mỗi cái cho phép rate 10 và burst 12 thì quota thực của một tenant là khoảng 30 req/s và burst 36, gấp 3 lần ý định, và `noisy` cộng `shop` (30 + 5 = 35 req/s) lại vượt công suất khoảng 15 req/s. Cách đơn giản là chia quota cho số replica (rate khoảng 3,3 mỗi cái), nhưng khi cân bằng tải lệch thì tenant bị chặn oan. Bản production cần bộ đếm dùng chung, ví dụ Redis với script Lua để "nạp, so sánh, trừ" chạy nguyên tử, hoặc định tuyến cố định mỗi tenant về một replica. Cần quyết định hành vi khi Redis lỗi (fail-open hay fail-closed, hoặc rơi về bucket cục bộ). Provider giới hạn theo token đầu vào mỗi phút (ITPM) chứ không theo số request, nên production nên giới hạn theo token thay vì chỉ theo req/s, vì một request lớn tốn nhiều quota hơn nhiều request nhỏ.

## Phần D: Capacity, đầu gối, Little's law
 
**D1.** Đầu gối trước và sau, goodput theo offered:
 
`lab.py` định nghĩa đầu gối là bậc tải đầu tiên có `good_rate` < 0,99, không phải bậc p95 vượt 800 ms. Mỗi bậc chạy 6 s, tải chia đều cho `shop`, `bank`, `batch` (không có `noisy`), và `goodput_rps` = `good_rate` × số request ÷ 6. Cả ba bản đều có đầu gối ở **16 req/s** (`good_rate` lần lượt 0,9238 / 0,8857 / 0,9619); đến 12 req/s cả ba còn `good_rate` = 1,0 và p95 chỉ 375–406 ms.
 
| offered (req/s) | starter (`results/before/ramp.csv`): good_rate / goodput | tắt shedding, bucket 10/12 (`results/ramp_no_shed/ramp.csv`) | bản cuối (`results/ramp.csv`) |
|---|---|---|---|
| 12 | 1,0 / 11,83 | 1,0 / 11,83 | 1,0 / 11,83 |
| 16 | 0,9238 / 16,17 | 0,8857 / 15,5 | 0,9619 / 16,83 |
| 20 | 0,3448 / 6,67 | 0,319 / 6,17 | 0,8707 / 16,83 |
| 24 | 0,2759 / 6,67 | 0,2966 / 7,17 | 0,6759 / 16,33 |
| 28 | 0,1017 / 3,0 | 0,1073 / 3,17 | 0,5706 / 16,83 |
 
Sau đầu gối, starter có `success_rate` luôn 1,0 nhưng `good_rate` sụp từ 0,92 xuống 0,10 và p95 lên tới 5375 ms ở 28 req/s: mọi request đều được trả lời nhưng hầu hết quá chậm để dùng. Bản cuối giữ goodput phẳng ở 16,33–16,83 req/s với p95 625–703 ms từ 16 đến 28 req/s. `success_rate` bằng `good_rate` ở 16 và 20 req/s, và lệch nhẹ ở 24 (0,6828 so với 0,6759) và 28 req/s (0,5763 so với 0,5706): vài request được nhận vẫn trượt SLO, còn phần lớn request còn lại bị từ chối nhanh. Bản tắt shedding giữ nguyên token bucket 10/12 nhưng `success_rate` vẫn 1,0 ở mọi bậc (bucket gần như không từ chối ở ramp, vì mỗi tenant chỉ nhận tối đa 9,3 req/s) và goodput ở 28 req/s là 3,17, gần bằng starter (3,0); nên cải thiện đến từ shedding chứ không phải từ bucket. Chỉ so starter với bản cuối thì không phân biệt được hai thứ này. Bucket ít tác dụng ở ramp vì ngưỡng 10 req/s mỗi tenant cao hơn nhiều phần chia đều khoảng 15 ÷ 3 = 5 req/s, nên ba tenant cộng lại vẫn có thể vượt công suất.
 
**D2.** Kiểm Little's law:
 
Thời gian một request giữ slot lúc không xếp hàng là `total_ms` trong `results/baseline.requests.jsonl` (137 request, tải thấp): trung bình **401,7 ms** (trung vị 391, khoảng 359–594), cao hơn giá trị danh nghĩa 376 ms khoảng 7%. TTFT trung bình đo được là 134,8 ms và TPOT trung bình 8,61 ms (trung vị 8,58), đều cao hơn danh nghĩa (120 ms và 8 ms). Giả thuyết chưa kiểm chứng: TTFT trong log rơi vào các giá trị cách nhau khoảng 15,6 ms (93, 109, 125, 140, 156…), giống độ phân giải của đồng hồ ngủ trên Windows, nên `time.sleep` làm tròn lên và cộng thêm trung bình khoảng 8 ms; phần còn lại có thể là chi phí HTTP và lập lịch luồng của gateway vì TTFT đo từ lúc gateway nhận request. Với S = 6 slot, thông lượng lý thuyết tối đa = S ÷ W = 6 ÷ 0,4017 ≈ **14,9 req/s**. Dùng Little ngược: L = λ × W = 12 × 0,4017 ≈ **4,8** request trong hệ thống ở 12 req/s (dưới 6 slot nên hầu như không có hàng đợi), và 16 × 0,4017 ≈ **6,4** ở 16 req/s (vượt 6 slot nên hàng đợi tăng dần, hệ số sử dụng 16 ÷ 14,9 ≈ 1,07). Điều này giải thích vì sao đầu gối nằm ở 16 req/s.
 
`max_goodput_rps` là 16,17 (starter), 15,5 (tắt shedding) và 16,83 (bản cuối), đều vượt 14,9. Tôi giải thích như sau (suy luận, chưa kiểm chứng): cột `ok` của bản cuối nằm ở 99–102 từ 16 đến 28 req/s, tức hệ thống bão hòa ở khoảng 100 request hoàn thành mỗi bậc. 102 request × 0,4017 s ÷ 6 slot ≈ 6,8 s, lớn hơn cửa sổ 6 s, nên một phần request hoàn thành sau khi cửa sổ đã đóng nhưng vẫn được chia cho mẫu số 6 s. Số request thực tế mỗi bậc cũng không đúng bằng offered × 6 (ví dụ 105 ở bậc 16 so với 96). Vậy 14,9 req/s đúng về bậc độ lớn nhưng goodput đo trên cửa sổ 6 s bị thổi phồng khoảng 13% (16,83 so với 14,9).
 
**D3.** Số replica cho 60 req/s và giả định:
 
Tôi không vận hành ở đầu gối vì ở đó hệ số sử dụng sát 1, hàng đợi không ổn định, và một dao động nhỏ của tải làm TTFT vượt SLO. Điểm làm việc là bậc cuối còn `good_rate` ≥ 0,99, 12 req/s mỗi replica: ở bậc này cả ba bản có `good_rate` = 1,0 và p95 375–406 ms, p99 422–484 ms (`results/ramp.csv`, `results/before/ramp.csv`, `results/ramp_no_shed/ramp.csv`), hệ số sử dụng 12 × 0,4017 ÷ 6 ≈ 80%, L ≈ 4,8. Bậc kế tiếp (16 req/s) đã có `good_rate` < 0,99, và vì ramp chỉ có bước 4 req/s nên điểm thật nằm đâu đó giữa 12 và 16. Khi đó 60 ÷ 12 = **5 replica**, và dự phòng N+1 cho một replica hỏng là **6 replica** (5 replica còn lại vẫn chịu 60 req/s). Nếu dùng đầu gối 16 req/s thì chỉ cần 60 ÷ 16 = 3,75 → 4 replica, nhưng không còn dư nếu một replica hỏng và không có biên cho dao động. Giới hạn ITPM có thể là nút cổ chai trước số slot: `ITPM_PER_KEY` = 60.000 token/phút = 1.000 token/s mỗi khoá (`vlab/provider.py:35`), mỗi request 72 token đầu vào (`results/baseline.requests.jsonl`), nên một khoá chịu được tối đa 1.000 ÷ 72 ≈ 13,9 req/s. Ở 60 req/s chia đều cho ba khoá (`shop`, `bank`, `batch`) mỗi khoá nhận 20 req/s = 1.440 token/s = 86.400 token/phút, vượt hạn mức khoảng 44% (khoảng 31% token bị từ chối), nên 5–6 replica chưa đủ nếu hạn mức khoá giữ 60.000/phút: tổng tối đa chỉ khoảng 3 × 13,9 ≈ 41,7 req/s (55,6 req/s nếu cả bốn khoá, kể cả `noisy`). Cần nâng hạn mức mỗi khoá lên ít nhất 86.400 token/phút (nên có biên, ví dụ ≥ 110.000) hoặc dùng thêm khoá (ít nhất 5 khoá để đạt 60 req/s, 7 khoá nếu chỉ chạy ở 70% hạn mức). Ramp trong lab không phát hiện điều này vì mỗi bậc chỉ đo một replica ở tải thấp hơn nhiều (12 req/s chia ba khoá là 4 req/s mỗi khoá). Giả định: tải chia đều giữa replica, W không đổi khi scale, provider scale tuyến tính, hạn mức ITPM tính theo khoá nên nhiều replica dùng chung một khoá chia nhau cùng một hạn mức. Ramp đo gateway và provider như một khối nên không cho biết công suất riêng của gateway; tôi giả định gateway không phải nút cổ chai vì mỗi request chỉ tốn CPU nhỏ so với 0,39 s chờ provider, và để kiểm chứng cần đo gateway riêng. Token bucket theo tenant ở mỗi replica làm quota thực của tenant nhân với số replica (xem C3).

## Phần E: Cảnh báo, runbook, postmortem
 
**E1.** Ngưỡng và % budget mỗi rule (`submission/alerts.json`, kết quả `results/e_step1_rules/alerts.json`):
 
| rule | mức | cửa sổ dài / ngắn | burn | % budget 30 ngày tại ngưỡng | bắt sự cố | trễ đo được |
|---|---|---|---|---|---|---|
| fast-burn-1h | page | 60 / 5 phút | 14,4 | 14,4 × 60 ÷ 43.200 = 2% | fast_burn (burn 25) | 34 phút |
| slow-burn-6h | page | 360 / 30 phút | 6 | 6 × 360 ÷ 43.200 = 5% | slow_burn (burn 8) | 273 phút |
| chronic-3d | ticket | 4320 / 360 phút | 1 | 1 × 4320 ÷ 43.200 = 10% | chronic (burn 2) | 2200 phút |
 
Kết quả: cả ba sự cố được bắt đúng mức (`chronic_ticketed` = true, `chronic_paged` = false, `blip_paged` = false) và `noise_pages` giảm từ 5 xuống 0 (`results/before/alerts.json` so với `results/e_step1_rules/alerts.json`). Cái giá là độ trễ: rule khởi đầu `error-rate-5m` page ngay phút 0 nhưng page oan blip, page chronic (lẽ ra chỉ cần ticket) và bắn 5 lần nhiễu.
 
Độ trễ khớp công thức "ngưỡng ÷ burn × cửa sổ dài": fast_burn 14,4 ÷ 25 × 60 ≈ 34,6 phút (đo 34, rule bắn ở phút thứ 35 của sự cố vì tính theo phút nguyên và so sánh nghiêm ngặt), slow_burn 6 ÷ 8 × 360 = 270 (đo 273), chronic 1 ÷ 2 × 4320 = 2160 (đo 2200). Chênh lệch tối đa khoảng 2%; có thể do làm tròn phút, lỗi nền và nhiễu lấy mẫu, nhưng tôi chưa tách riêng từng nguyên nhân. Ngưỡng 14,4 ứng với 2% budget trong 1 giờ: lúc page ở phút 34, sự cố đã tiêu khoảng 2% theo lý thuyết, hoặc khoảng 2,6% theo đo thực (34 ÷ 60 × 4,66%, ước lượng, vì lưu lượng 10:00 cao hơn trung bình tháng). Cột `budget_consumed` đo thực tế (fast 4,66%, slow 2,4%, blip 0,29%, chronic 19,13%) khác ước lượng danh nghĩa (3,5%, 6,7%, 0,2%, 20%) vì chia cho tổng request cả tháng nên phụ thuộc lưu lượng theo giờ: slow_burn bắt đầu lúc 2 giờ sáng khi lưu lượng thấp. Cửa sổ ngắn bằng khoảng 1/12 cửa sổ dài giúp cảnh báo tắt nhanh sau khi sự cố kết thúc (nếu chỉ có cửa sổ dài, trung bình dài vẫn vượt ngưỡng nhiều phút sau đó) và loại các spike ngắn như blip. Chronic là ticket vì lỗi 2% kéo dài ba ngày tiêu hết budget sau khoảng 15 ngày, đủ thời gian xử lý trong giờ làm việc và không đáng đánh thức ai lúc nửa đêm.
 
**E2.** Runbook cảnh báo page nhanh (`fast-burn-1h`):
 
*Triệu chứng.* Page `fast-burn-1h`: tỉ lệ lỗi trung bình 1 giờ và 5 phút đều vượt 14,4% (đang tiêu 2% budget 30 ngày mỗi giờ). *Chẩn đoán (5 phút).* Đếm log gateway theo `status`, `reason`, `tenant`, `model`, `fallback`, `attempts`, `ttft_ms` và truy một request bằng `correlation_id`:
- `reason` = `provider_503` hoặc `breaker_open` chiếm đa số: provider hoặc model chính hỏng.
- `tenant_rate_limit` (429) tập trung ở một tenant: tenant ồn.
- `reason` = `shed` tăng nhanh: quá tải, vượt công suất. Log không có `inflight`, nên ước lượng số request đồng thời bằng cách đếm các request trùng thời điểm (từ `correlation_id` và `total_ms`); nên bổ sung metric `inflight` (xem E3).
- `attempts` và `ttft_ms` cùng tăng: retry khuếch đại tải.
 
*Giảm thiểu, từ ít rủi ro đến nhiều rủi ro:* (1) kiểm tra thay đổi hoặc triển khai gần thời điểm bắt đầu và rollback nếu trùng; (2) xác nhận breaker và `fallback_model` đang hoạt động (tỉ lệ `fallback` = true tăng, `success_rate` phục hồi), vì không đổi cấu hình; (3) nếu một tenant gây tải, siết hạn mức tenant đó; (4) hạ `max_inflight` để shed sớm, chấp nhận mất một phần request nhưng giữ TTFT cho request còn lại (lưu ý: shedding đổi lỗi chậm thành lỗi nhanh, request bị shed vẫn tính là lỗi nên burn rate không giảm ngay; ở Phần D `success_rate` giảm từ 1,0 xuống 0,58 ở 28 req/s trong khi goodput giữ phẳng khoảng 16,8 req/s, `results/ramp.csv`; chỉ có ích nếu phần bị shed vốn sẽ trượt SLO); (5) giảm `max_attempts` nếu `attempts` cao, tránh khuếch đại; (6) thêm replica hoặc nâng hạn mức ITPM của khoá (kiểm tra D3 trước). *Escalate* khi sau 15 phút burn vẫn trên 14,4, khi nhiều tenant quan trọng cùng bị, hoặc nguyên nhân nằm ở provider. *Đóng* khi cả cửa sổ 60 phút và 5 phút đều dưới 14,4 (rule tự tắt) và ổn định thêm 30 phút; sự cố tiêu từ 2% budget trở lên thì viết postmortem.
 
**E3.** Postmortem sự cố `fast_burn` (sự cố giả lập, không đổ lỗi):
 
*Tóm tắt.* Một sự cố tỉ lệ lỗi 25% kéo dài 60 phút (phút 7800, ngày 5, 10:00) làm cảnh báo `fast-burn-1h` page ở phút 34. *Tác động.* Tiêu 4,66% budget 30 ngày (đo thực, `results/e_step1_rules/alerts.json`); khoảng 2,6% đã tiêu trước khi page (ước lượng). *Timeline.* 10:00 lỗi bắt đầu; 10:34 page; các mốc sau page là giả định cho bài tập: 10:40 on-call xác nhận lỗi tập trung ở một provider, 10:50 áp dụng giảm thiểu, 11:00 sự cố kết thúc và cảnh báo tự tắt ngay sau đó, khi cửa sổ 5 phút xuống dưới ngưỡng. *Nguyên nhân gốc (giả định).* Lỗi nằm ở lớp dùng chung của provider (cả hai model cùng bị ảnh hưởng), nên nằm ngoài tầm với của breaker và fallback. *Điều làm tốt.* Rule bắt đúng sự cố và không page blip hay nhiễu (`noise_pages` = 0); breaker và fallback ở Phần B cứu được lỗi riêng của model chính (`outage` success 1,0, `results/step4_fallback/chaos.json`) nhưng không cứu được lỗi theo khoá dùng chung cho cả hai model (`ratelimit` success vẫn 0,8272), nên không hấp thụ được sự cố giả định này. *Cần cải thiện.* Độ trễ phát hiện 34 phút là cái giá của việc loại nhiễu; chưa có tín hiệu riêng cho `fallback_share` để biết dịch vụ đang suy giảm chất lượng. *Hành động (vai trò, không phải tên người).* SRE on-call: đánh giá thêm một rule page tốc độ cao (cửa sổ ngắn hơn, burn cao hơn) cho sự cố rất nặng, và kiểm tra nó không bắn oan trên blip và spike 1 phút trước khi bật. Chủ dịch vụ gateway: thêm cảnh báo ticket theo `fallback_share` và bổ sung metric `inflight` vào log để người trực chẩn đoán quá tải. Trưởng nhóm nền tảng: rà soát hạn mức ITPM theo khoá trước khi tăng lưu lượng (D3).

## Ghi chú dùng AI

**Công cụ:** Claude Code (Anthropic, mô hình Claude Sonnet 5.5) chạy trong VS Code.

**Dùng vào việc gì:**
- Giải thích khái niệm (SLI/SLO, burn rate, token bucket, Little's law, circuit breaker...) và chỉ ra cách gateway gọi từng hook trong `submission/policy.py` (đọc `vlab/gateway.py`, `vlab/provider.py`, `lab.py`).
- Đặt câu hỏi gợi ý trước mỗi bước, rồi đọc bản nháp và các con số của tôi để chỉ ra chỗ sai hoặc thiếu cơ chế.
- Chạy các lệnh `lab.py` theo yêu cầu của tôi và lưu bản sao kết quả vào `results/` (`before`, `step1_retry` đến `step4_fallback`, `c_step1_bucket`, `c_step2_shed`, `ramp_no_shed`, `b3_wait_full`, `e_step1_rules`). Các thí nghiệm dùng bản `policy.py` sao chép ở thư mục tạm qua `--policy` (starter lấy từ git, bản tắt shedding, bản chờ đủ `retry-after`), không sửa `submission/policy.py` cho thí nghiệm.
- Điền các dòng số đo trong bảng B1 và đoạn đo B3 (bảng so sánh chờ đủ `retry-after` với kẹp 0,3 s) từ các tệp `results/`, và sửa một câu ở B3 cùng một comment ở `submission/policy.py` theo nhận xét của tôi.
- Khi phát hiện bucket 6/10 làm hỏng baseline và chaos, chạy ba cấu hình thử (rate 9/12, 10/12, 9,5/14) trên bản sao `policy.py` vào `results/fix_*`; tôi tự chọn 10/12 và tự sửa `CONFIG`. Sau lần `lab.py all` cuối, AI chạy lại bản tắt shedding với đúng cấu hình cuối và đồng bộ các con số trong A, C1 (viết lại đoạn có giá trị cuối và ba cấu hình thử), C2, C3, D1–D3 và E2 theo các tệp `results/` mới.

**Không dùng AI để:** viết các hook và chọn tham số trong `submission/policy.py`, viết `submission/alerts.json`, hay viết các lập luận còn lại của báo cáo (A, B2, C, D, E) là do tôi tự làm; phần AI đụng vào chỉ là các số liệu và đoạn C1 nêu ở trên, và tôi đã đọc lại.

**Cách tôi kiểm tra lại:** trước mỗi lần đo tôi tự ghi dự đoán rồi so với số đo; các con số trong báo cáo đều lấy từ `results/` kèm đường dẫn; các phép tính chính (p95 từ `baseline.requests.jsonl`, W trung bình, thông lượng Little, công thức độ trễ của burn rate, giới hạn ITPM) được tính lại độc lập từ các tệp JSON/JSONL, và chỗ nào chưa kiểm chứng tôi ghi rõ là giả thuyết.
