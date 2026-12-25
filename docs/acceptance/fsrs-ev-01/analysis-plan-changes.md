# Thay đổi so với kế hoạch phân tích

`analysis-plan.md` giữ nguyên bản đã khóa. File này chỉ ghi phần thêm vào sau đó.

## 1. Phân tích bổ sung cho B9: `lam` theo từng mức lượt ôn

- **Ghi lúc:** 2026-12-24T15:07:24Z. Khi đó đã có kết quả của nhóm chọn; lệnh `report` đang chạy và **chưa xem bất kỳ kết quả nào của nhóm báo cáo**.
- **Lý do:** `lam` chọn theo B6 là 0,0078125, giá trị nhỏ nhất được phép thử. Nó được chọn khi mỗi người có trung bình khoảng 20.000 lượt để học. B9 dùng lại giá trị này cho 100 lượt, nơi thành phần phạt cần mạnh hơn nhiều. Vì vậy B9 có thể trả lời câu "`lam` này có hợp với ít lượt ôn không" thay vì "tham số riêng có ích không".
- **Phần thêm:** với mỗi mức 100, 500, 2.000, 10.000, chọn riêng một `lam` **trên nhóm chọn**, trong dãy 0,0078125; 0,03125; 0,125; 0,5; 2; 8; 32; 128; 512, theo log loss kiểm tra trung bình thấp nhất. Sau đó tính lại B9 trên nhóm báo cáo với bốn `lam` này. Không mở rộng dãy.
- **Không đổi:** mẫu, cách lọc, chỉ số, cách kết luận và kết quả B9 theo kế hoạch. Báo cáo ghi cả hai, và nói rõ kết quả nào là bổ sung.

## 2. Chẩn đoán: học từ những lượt gần nhất

- **Ghi lúc:** 2026-12-24T15:40:21Z, **sau khi đã xem kết quả của nhóm báo cáo**. Vì vậy đây chỉ là chẩn đoán để hiểu kết quả B9, không phải bằng chứng để kết luận.
- **Lý do:** B9 cho thấy tham số riêng học từ 10.000 lượt đầu kém mặc định, trong khi học từ toàn bộ phần học thì tốt hơn. N lượt đầu của người dùng lâu năm cách phần kiểm tra hàng trăm ngày trở lên, nên B9 trộn hai nguyên nhân: ít dữ liệu và dữ liệu cũ.
- **Phần thêm:** lặp lại phép tính ở mục 1, cùng `lam`, cùng người, cùng phần kiểm tra, nhưng học từ N lượt được chấm **cuối cùng** của phần học.
- **Không đổi:** mọi kết quả khác.
