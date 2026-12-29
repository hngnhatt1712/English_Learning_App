# API

| File | Vai trò |
|---|---|
| [`api-contract.md`](api-contract.md) | **Nguồn chuẩn.** Quy ước, mã lỗi, từng endpoint, luật tính điểm và lịch ôn. Code khác contract thì sửa code |
| [`openapi.json`](openapi.json) | Đặc tả OpenAPI 3.1 xuất từ code backend. Không sửa bằng tay |
| [`index.html`](index.html) | Trang Swagger UI để đọc `openapi.json` |

## Xem bằng Swagger UI

**Chỉ đọc, không cần backend.** Chạy ở thư mục gốc của repo, cần mạng để tải Swagger UI:

```powershell
python -m http.server 8090 --bind 127.0.0.1 --directory docs/api
```

Mở <http://127.0.0.1:8090/>.

**Gửi thử request.** Chạy backend trên máy (xem [README](../../README.md)) rồi mở <http://127.0.0.1:8000/docs>. Gọi `POST /api/v1/auth/login`, chép `accessToken`, bấm **Authorize** và dán vào.

## Nhóm endpoint

36 endpoint. Trừ `/health`, mọi đường dẫn bắt đầu bằng `/api/v1`.

| Nhóm | Endpoint |
|---|---|
| Hệ thống | `GET /health` |
| Tài khoản | `/auth/register`, `/auth/login`, `/auth/me`, `/auth/logout`, `/auth/change-password`, `/auth/forgot-password`, `/auth/forgot-password/verify-otp`, `/auth/reset-password` |
| Hồ sơ | `GET`, `PUT /profile` |
| Nội dung học | `/levels`, `/topics`, `/topics/{topicId}`, `/lessons/{lessonId}` |
| Round | `/rounds/{roundId}`, `/rounds/{roundId}/submit`, `/rounds/{roundId}/vocabulary-action`, `/questions/{questionId}/check` |
| Từ vựng | `/vocabulary`, `/vocabulary/quiz`, `/vocabulary/quiz/submit` |
| Flashcard | `/flashcards`, `GET`, `POST /flashcards/review`, `/flashcards/{vocabularyId}/memory`, `/flashcards/memory/simulate` |
| Ngữ pháp | `/grammar`, `/grammar/{grammarLessonId}`, `/grammar/{grammarLessonId}/quiz`, `/grammar/quiz/submit` |
| Tổng hợp | `/home`, `/progress` |
| Thông báo | `GET`, `PUT /notifications/settings`, `/notifications/device-token` |

## Khi sửa API

1. Sửa `api-contract.md` trước, trong cùng PR với code.
2. Xuất lại đặc tả, chạy trong `backend/`: `.venv\Scripts\python.exe scripts/export_openapi.py --write`
3. Commit cả hai file. CI so `openapi.json` với code, và test so danh sách endpoint với mục 5 của contract.
