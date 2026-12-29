# Đánh giá thuật toán ôn tập

App dùng FSRS-6 để quyết định ngày ôn lại từng từ. Thư mục này giữ số liệu cho lựa chọn đó. Code nằm ở [`backend/research/fsrs`](../../backend/research/fsrs/README.md) và app không dùng tới.

| Thư mục | Câu hỏi | Kết quả chính |
|---|---|---|
| [`anki-evaluation/`](anki-evaluation/README.md) | FSRS-6 mặc định có đoán trí nhớ tốt hơn SM-2 không? | Có, trên lịch sử thật của 50 người dùng Anki: log loss 0,397 so với 0,418, càng thấp càng tốt. Chênh lệch nhỏ |
| `simulation/` | Bộ tối ưu tham số có chạy đúng không? | Có, trên người học giả lập đã biết trước tham số |

- Số liệu đo **độ chính xác khi dự đoán**, chưa chứng minh học bằng FSRS thì nhớ tốt hơn.
- `anki-evaluation/analysis-plan.md` được khóa bằng mã SHA-256 trước khi xem dữ liệu. **Không sửa file này**, chương trình sẽ từ chối chạy.
- Dữ liệu Anki gốc không được phát tán lại nên không có trong repo.
