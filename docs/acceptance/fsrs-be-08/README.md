# FSRS-BE-08: nghiệm thu backend FSRS

Tài liệu cho báo cáo môn học. Vận hành hằng ngày: [fsrs-runbook.md](../../backend/fsrs-runbook.md). Quy tắc đầy đủ: `api-contract.md` mục 1.3, 7.7, 9.4 và 16.7.

## Vấn đề

App dạy từ vựng bằng thẻ. Ôn quá sớm thì tốn thời gian, ôn quá muộn thì quên mất. Bản đầu dùng SM-2, một công thức từ thập niên 1980 chỉ nhân khoảng ôn với một hệ số. SM-2 không cho biết bé **còn nhớ bao nhiêu**, nên app không thể hiện mức nhớ hay vẽ đường cong quên.

FSRS-6 mô tả trí nhớ về mỗi từ bằng hai con số:

- **S, độ bền:** sau S ngày, khả năng nhớ còn 90%.
- **D, độ khó** của từ với người học, từ 1 đến 10.

Từ S và số ngày đã qua, ta tính được **R**, khả năng còn nhớ lúc này. Lịch ôn đặt vào ngày R dự kiến giảm còn 90%.

## Cách làm

```mermaid
flowchart LR
    A[Bé chấm thẻ:<br/>Quên, Khó, Nhớ, Dễ] --> B[Khóa dòng user<br/>và dòng thẻ]
    B --> C{SRS_ALGORITHM}
    C -->|fsrs| D[Đổi thẻ SM-2 sang S, D nếu cần<br/>rồi tính S, D mới và khoảng ôn]
    C -->|sm2| E[Tính lịch SM-2<br/>xóa S, D]
    D --> F[Ghi thẻ, review_logs, streak<br/>trong một transaction]
    E --> F
    F --> G[Trả lịch mới và mức nhớ]
```

- Toàn bộ kết quả được tính xong rồi mới ghi. Bước nào lỗi thì không có gì được ghi.
- Công thức nằm trong `fsrs_core.py`, là hàm thuần không đụng database, nên kiểm được bằng số.
- Android chỉ hiển thị. Server tính mọi con số.

## Các điểm khó

| Vấn đề | Cách giải quyết |
|---|---|
| **Ngày lịch hay 24 giờ.** Ôn 20:00 hôm nay rồi 08:00 hôm sau mới cách 12 giờ | Tính theo ngày lịch Việt Nam, nên đó là 1 ngày. Bé học theo ngày, không theo giờ |
| **Thẻ đang học bằng SM-2** không có S, D | Quy đổi từ khoảng ôn và hệ số cũ ở **lần chấm kế tiếp**. Không sửa hàng loạt, lịch cũ giữ nguyên cho tới khi bé chấm |
| **Bấm Quên** | Khoảng ôn là 0: từ ở lại hàng đợi hôm nay. Ngay sau khi chấm, R luôn là 100%, nên cần quy tắc riêng để không hiện "Nhớ chắc" cho từ vừa quên |
| **Hai thiết bị chấm cùng lúc** | Khóa dòng trước khi đọc. Lượt sau tính tiếp từ kết quả của lượt trước, không mất lượt nào |
| **Quay lui khi FSRS có sự cố** | Đổi một biến môi trường rồi khởi động lại. Hệ số của SM-2 vẫn được cập nhật trong lúc chạy FSRS, nên không cần sửa dữ liệu |
| **Tham số riêng cho từng người khi ít dữ liệu** | Bộ tối ưu dễ học vẹt. Ta thêm khoản phạt kéo về bộ mặc định, và quyết định app dùng chung bộ mặc định vì chưa đủ bằng chứng để làm khác |

## Bằng chứng

### Công thức đúng

Đối chiếu với thư viện tham chiếu `py-fsrs` 6.3.4 trên 2.000 chuỗi ôn ngẫu nhiên (12.766 lượt). Thư viện này chỉ dùng trong test, app không phụ thuộc vào nó.

### Chạy đúng trên dữ liệu và server thật

Kiểm ngày 2026-12-25 trên database phát triển.

- **Quét chỉ đọc:** 88 dòng tiến độ của 5 người dùng, 67 thẻ từng ôn bằng SM-2 và chưa quy đổi. Mọi thẻ tính được cả bốn đánh giá ở cả hai thuật toán, không có ngoại lệ. Khoảng ôn dự kiến của 67 thẻ (nhỏ nhất, trung vị, lớn nhất): Quên 0/0/0, Khó 4/4/5, Nhớ 6/6/7, Dễ 10/10/13 ngày.
- **Luồng API:** 14 bước với hai tài khoản thử, đều đạt. Sau mỗi lượt chấm, số từ đến hạn ở hàng đợi, Home, Progress và phần nhắc ôn bằng nhau.
- **Đồng thời:** 8 đợt, mỗi đợt hai phiên chấm cùng một thẻ. Đủ 16 dòng log, lượt sau nối đúng kết quả của lượt trước.
- **Quay lui:** chuyển sang SM-2, chấm, rồi trở lại FSRS mà không sửa dữ liệu. Giá trị cờ sai thì server không khởi động.
- Xong việc, hai tài khoản thử đã bị xóa và mọi bảng giống hệt lúc bắt đầu.

### Bộ test

| Bộ | Kết quả |
|---|---|
| Backend, 4 tiến trình, có PostgreSQL | 3.257 đạt, 0 hỏng, 0 bỏ qua, khoảng 16 phút trên máy đang bận |
| Nghiên cứu (`research/`) | 145 đạt, 0 hỏng, 0 bỏ qua |

Cách chạy: [running-tests.md](../../backend/running-tests.md).

### Dự đoán trí nhớ trên dữ liệu thật

Trên mẫu 50 người dùng Anki, FSRS mặc định dự đoán tốt hơn SM-2 đã hiệu chỉnh, log loss 0,397 so với 0,418, cách biệt nhỏ. Log loss là điểm phạt cho dự đoán sai, càng thấp càng tốt. Cách làm, khoảng tin cậy và biểu đồ: [FSRS-EV-01](../fsrs-ev-01/README.md).

## Giới hạn

- Các con số trên đo **độ chính xác khi dự đoán**. Chúng chưa cho biết bé học bằng FSRS có nhớ tốt hơn hay không. Muốn biết phải thử nghiệm trên người học.
- Người dùng Anki phần lớn không phải trẻ em Việt Nam học tiếng Anh.
- Lúc nghiệm thu, database phát triển chưa có lượt ôn FSRS nào của người dùng thật. Phần nối tiếp của `review_logs` mới được kiểm bằng tài khoản thử.
- Quy đổi từ SM-2 là ước lượng, vì SM-2 không lưu đủ thông tin.
- Mới chạy trên Windows với Python 3.14.6. Chưa chạy trên Linux hay Python 3.11.
