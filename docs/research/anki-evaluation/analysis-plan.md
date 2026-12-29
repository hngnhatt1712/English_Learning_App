# Kế hoạch phân tích FSRS-EV-01

Bản này được khóa **trước khi tải bất kỳ dòng dữ liệu nào**. Mã SHA256 và thời điểm khóa nằm ở `analysis-plan.lock.json`. File này không được sửa sau khi khóa; nếu buộc phải đổi, thay đổi được ghi riêng ở `analysis-plan-changes.md` kèm lý do và thời điểm.

Trước khi khóa, chỉ đọc: README, giấy phép, danh sách file và dung lượng của bộ dữ liệu, cùng bảng kết quả công khai của srs-benchmark.

## Câu hỏi

1. FSRS-6 mặc định có dự đoán trí nhớ tốt hơn SM-2 của app không?
2. Tối ưu tham số riêng cho từng người có tốt hơn bộ mặc định không, và cần bao nhiêu lượt ôn?

## Dữ liệu

`open-spaced-repetition/anki-revlogs-10k`, commit `75299740cff05894ef42d7ad990666691efdd2da`. Chỉ dùng `revlogs`, các cột `card_id`, `day_offset`, `rating`, `elapsed_days`. Nguồn cho biết đây là mẫu ngẫu nhiên các bộ thẻ có từ 5.000 lượt ôn trở lên.

Seed chung: `20261224`.

## B1. Mẫu

- Sắp danh sách ID người dùng tăng dần rồi hoán vị ngẫu nhiên bằng seed chung.
- 20 người đầu là **nhóm chọn** (`C01`–`C20`), 50 người tiếp theo là **nhóm báo cáo** (`U01`–`U50`), phần còn lại là danh sách dự phòng theo đúng thứ tự.
- Người không đạt B2 được thay bằng người dự phòng kế tiếp. Xét nhóm chọn trước, nhóm báo cáo sau, dùng chung một danh sách dự phòng.
- Việc xét điều kiện B2 chỉ dùng **số lượng** lượt ôn, không dùng kết quả dự đoán.
- Không tính chỉ số nào trên nhóm báo cáo trước khi có file cấu hình đã khóa từ nhóm chọn.

## B2. Lọc

Thực hiện theo thứ tự:

1. **Đối chiếu số ngày.** Trên dữ liệu gốc, với mọi cặp lượt liên tiếp của một thẻ mà `elapsed_days ≠ −1`, so hiệu `day_offset` với `elapsed_days`. Nếu tỷ lệ lệch trên toàn bộ các dòng của một nhóm vượt 0,1% thì dừng và tìm nguyên nhân. Người có tỷ lệ riêng vượt 0,1% được liệt kê trong báo cáo. Phân tích luôn dùng hiệu `day_offset`.
2. **Thiếu lịch sử.** Bỏ thẻ mà dòng gốc đầu tiên không có `elapsed_days = −1`.
3. **Đặt lại.** `elapsed_days = −1` xuất hiện lần nữa trong một thẻ thì từ dòng đó tính là thẻ mới.
4. **Rating sai.** Bỏ dòng có `rating` ngoài 1–4. Nếu dòng bị bỏ là lượt đầu tiên của thẻ (hoặc của thẻ mới sau khi tách) thì phần đó thiếu lịch sử và bị bỏ cả.
5. **Quá nhiều lượt.** Người còn trên 100.000 lượt: xếp thẻ theo thứ tự ngẫu nhiên bằng seed, lấy lần lượt cho tới thẻ cuối cùng mà tổng số lượt vẫn không vượt 100.000. Lịch sử từng thẻ giữ nguyên.
6. **Quá ít lượt.** Sau khi chia dữ liệu, người có dưới 1.000 lượt được chấm ở phần học hoặc dưới 200 ở phần kiểm tra bị thay.

Báo cáo số người, thẻ, lượt trước và sau từng bước.

## B3. Chia dữ liệu và chấm điểm

- Xếp mọi lượt ôn còn lại của một người theo thời gian. Ngày chứa lượt ở vị trí 80% và mọi ngày sau đó là phần kiểm tra; các ngày trước đó là phần học. Một ngày không nằm ở cả hai phần.
- Lượt được chấm: không phải lượt đầu của thẻ và cách lượt trước ít nhất 1 ngày.
- Nhãn: Hard, Good, Easy là nhớ; Again là quên.
- Mọi phương pháp chấm trên đúng cùng một tập lượt. Khi dự đoán một lượt ở phần kiểm tra, mọi phương pháp được biết toàn bộ lịch sử trước đó của thẻ, kể cả những lượt trước nằm trong phần kiểm tra; tham số thì chỉ học từ phần học.

## B4. Phương pháp

| Mã | Phương pháp | Học gì từ phần học của từng người |
|---|---|---|
| `AVG` | Luôn đoán tỷ lệ nhớ trung bình | Tỷ lệ nhớ trên các lượt được chấm |
| `SM2` | SM-2 của app, quy đổi theo B5 | Tùy biến thể: không gì, hoặc một hệ số |
| `FSRS-D` | FSRS-6, tham số mặc định | Không gì |
| `FSRS-O` | FSRS-6, tham số tối ưu | 21 tham số, bằng `optimize(data, lam=...)` |

Nếu bộ tối ưu không hội tụ, `FSRS-O` dùng tham số mặc định, đúng như bộ tối ưu trả về. Số trường hợp này được báo cáo.

## B5. Quy đổi SM-2

R = 0,9 khi `t = I`. Tám biến thể từ ba lựa chọn:

| Lựa chọn | Mức |
|---|---|
| Dạng đường quên | `power`: đường cong FSRS-6 mặc định với S = I; `exp`: 0,9^(t/I) |
| Lượt cùng ngày | `all`: tính mọi lượt, như app; `daily`: chỉ lượt đầu mỗi ngày của thẻ |
| Hiệu chỉnh | `raw`: không; `scaled`: thay I bằng k·I, một k cho mỗi người |

- `k` làm log loss phần học nhỏ nhất, tìm trong [0,01; 100]. Báo cáo số người có `k` chạm biên.
- Khoảng ôn bị chặn ở 36.500 ngày. Đếm số lượt được chấm có khoảng ôn bị chặn.
- Biến thể có log loss kiểm tra trung bình (mỗi người một phiếu) thấp nhất **trên nhóm chọn** trở thành `SM2` chính thức.
- `power/all/raw` là biến thể đúng như app đang chạy. Cả 8 biến thể được báo cáo trên nhóm báo cáo ở phụ lục.

## B6. Tham số `lam`

- Thử 0,5; 1; 2; 4; 8; 16 trên nhóm chọn. Chọn giá trị có log loss kiểm tra trung bình thấp nhất.
- Nếu giá trị tốt nhất nằm ở đầu dãy hoặc cuối dãy, thêm hai mức nhân đôi (hoặc chia đôi) về phía đó rồi chọn lại. Lặp tối đa ba lần. Nếu vẫn ở biên thì dùng giá trị đó và ghi rõ.

## B7. Chỉ số

- **Chính:** log loss trên phần kiểm tra của từng người, rồi trung bình với mỗi người một phiếu. R bị chặn trong [1e-6; 1 − 1e-6].
- **Phụ:**
  - *Sai số hiệu chỉnh:* xếp các lượt của một người theo dự đoán, chia 10 nhóm có số lượt bằng nhau, lấy trung bình có trọng số của |dự đoán trung bình − tỷ lệ nhớ thật|. Các lượt có cùng dự đoán chia đều kết quả cho nhau, để thứ tự của chúng không ảnh hưởng.
  - *AUC:* dự đoán bằng nhau tính nửa điểm.
  - *Log loss theo lượt:* trung bình trên mọi lượt của mọi người.
- Người có phần kiểm tra toàn nhớ hoặc toàn quên: không tính AUC, ghi số lượng, vẫn tính chỉ số khác.

## B8. So sánh và cách kết luận

Theo thứ tự quan trọng: (1) `FSRS-D` với `SM2`; (2) `FSRS-O` với `FSRS-D`; (3) `FSRS-D` với `AVG`.

- Chênh lệch = log loss phương pháp trước − log loss phương pháp sau. **Số âm nghĩa là phương pháp trước tốt hơn.**
- Khoảng tin cậy 95%: bootstrap theo người dùng, 10.000 lần, lấy phân vị 2,5% và 97,5%, seed cố định.
- Báo cáo thêm tỷ lệ người mà phương pháp trước có log loss thấp hơn.
- Khoảng nằm hoàn toàn về một phía của 0: "tốt hơn / kém hơn trên mẫu này", kèm độ lớn. Khoảng chứa 0: "chưa thấy khác biệt rõ ràng".
- Không điều chỉnh cho ba phép so sánh; phép (1) là phép chính.

## B9. Cần bao nhiêu lượt ôn

- Với mỗi người trong nhóm báo cáo, chỉ dùng 100, 500, 2.000, 10.000 lượt được chấm **đầu tiên theo thời gian** của phần học để tối ưu, với `lam` đã khóa. Phần kiểm tra giữ nguyên.
- Người không đủ lượt ở mức nào thì không tính ở mức đó. So với `FSRS-D` trên đúng những người còn lại, với cách tính ở B8.
- Câu trả lời là mức nhỏ nhất mà từ đó trở lên khoảng tin cậy luôn nằm hoàn toàn về phía tham số riêng tốt hơn.
- Vì nhóm người ở mỗi mức khác nhau, báo cáo thêm cùng phép tính trên riêng những người đủ 10.000 lượt.

## B10. Kiểm tra độ hợp lý

1. **Bảng công khai:** srs-benchmark (không tính lượt cùng ngày) có FSRS-6 tối ưu 0,346 và `AVG` 0,3945. Lệch quá 0,05 thì tìm nguyên nhân và giải thích.
2. **Kiểm bằng tay:** ba thẻ của ba người trong nhóm báo cáo, chọn bằng seed, tính lại bằng `fsrs_core` và code SM-2 của app. Sai lệch cho phép 1e-9 với R, 0 với khoảng ôn.
3. **Xáo nhãn:** với mỗi người trong nhóm báo cáo, hoán vị ngẫu nhiên rating giữa các lượt được chấm (cả phần học và kiểm tra), rồi chạy lại toàn bộ bốn phương pháp. Báo động rò rỉ khi một phương pháp có log loss trung bình thấp hơn `AVG` quá 0,002 **và** khoảng tin cậy nằm hoàn toàn dưới 0.
4. **Người bất thường:** mô tả ba người `FSRS-D` thắng `SM2` nhiều nhất và ba người thua nhiều nhất. Không loại ai khỏi kết quả.

## Biểu đồ hiệu chỉnh

`calibration.png` gộp mọi lượt kiểm tra của 50 người với trọng số 1/(số lượt của người đó), để mỗi người góp như nhau. Xếp theo dự đoán, chia 10 nhóm có tổng trọng số bằng nhau, vẽ dự đoán trung bình và tỷ lệ nhớ thật của từng nhóm.
