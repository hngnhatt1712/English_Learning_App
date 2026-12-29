# Database

PostgreSQL 17, 20 bảng nghiệp vụ cùng bảng `alembic_version`. Nguồn chuẩn là model trong `backend/app/models/` và migration trong `backend/alembic/versions/`. Tài liệu này phản ánh bản migration `e7b31f5c9a48`.

## Sơ đồ quan hệ

### Nội dung học

Dữ liệu này giống nhau với mọi người dùng, được nạp một lần khi cài đặt.

```mermaid
erDiagram
    levels ||--o{ topics : "có"
    topics ||--|| lessons : "có"
    lessons ||--o{ activities : "5 Round"
    topics ||--o{ vocabularies : "10 từ"
    levels ||--o{ vocabularies : "thuộc"
    levels ||--o{ grammar_lessons : "có"
    activities |o--o{ questions : "câu hỏi Round"
    topics |o--o{ questions : "Vocabulary Quiz"
    grammar_lessons |o--o{ questions : "Practice, Quiz"

    levels {
        uuid id PK
        varchar name
        int order_index UK
    }
    topics {
        uuid id PK
        uuid level_id FK
        varchar name
        varchar theme_key
        int order_index
    }
    lessons {
        uuid id PK
        uuid topic_id FK
        int order_index
    }
    activities {
        uuid id PK
        uuid lesson_id FK
        int round_number "1 đến 5"
        varchar round_type
    }
    vocabularies {
        uuid id PK
        uuid topic_id FK
        uuid level_id FK
        text word
        text meaning
        text phonetic
        text audio_url
    }
    grammar_lessons {
        uuid id PK
        uuid level_id FK
        varchar title
        text explanation
    }
    questions {
        uuid id PK
        varchar type
        varchar source
        jsonb payload
        uuid activity_id FK
        uuid topic_id FK
        uuid grammar_lesson_id FK
    }
```

### Người dùng và tiến độ

```mermaid
erDiagram
    levels |o--o{ users : "đang chọn"
    users ||--o{ user_topic_progress : "có"
    users ||--o{ user_round_progress : "có"
    users ||--o{ user_vocabulary_progress : "có"
    users ||--o{ review_logs : "có"
    users ||--o{ quiz_attempts : "làm"
    users ||--o{ password_reset_requests : "yêu cầu"
    topics ||--o{ user_topic_progress : "của"
    activities ||--o{ user_round_progress : "của"
    vocabularies ||--o{ user_vocabulary_progress : "của"
    vocabularies ||--o{ review_logs : "của"
    quiz_attempts ||--o{ quiz_answers : "gồm"
    questions ||--o{ quiz_answers : "của"

    users {
        uuid id PK
        varchar username UK
        varchar email UK
        varchar password_hash
        bigint auth_version
        uuid selected_level_id FK
        int current_streak
        date last_learning_date
    }
    user_topic_progress {
        uuid user_id PK
        uuid topic_id PK
        varchar status
        int stars "0 đến 15"
    }
    user_round_progress {
        uuid user_id PK
        uuid round_id PK
        varchar status
        numeric best_score
        int stars "0 đến 3"
        int attempts
    }
    user_vocabulary_progress {
        uuid user_id PK
        uuid vocabulary_id PK
        varchar status
        float stability "FSRS"
        float difficulty "FSRS"
        numeric ease_factor "SM-2"
        int interval
        timestamptz next_review
    }
    review_logs {
        uuid id PK
        uuid user_id FK
        uuid vocabulary_id FK
        smallint rating "1 đến 4"
        float predicted_r
        int interval_after
        varchar algorithm
    }
    quiz_attempts {
        uuid id PK
        uuid user_id FK
        varchar kind
        numeric score_percent
    }
    quiz_answers {
        uuid id PK
        uuid attempt_id FK
        uuid question_id FK
        boolean is_correct
        jsonb answer
    }
    password_reset_requests {
        uuid id PK
        uuid user_id FK
        varchar otp_hash
        int attempts
    }
```

### Thông báo

```mermaid
erDiagram
    users ||--o| notification_settings : "cài đặt"
    users ||--o{ device_tokens : "có"
    users |o--o{ reminder_events : "nhận"
    reminder_events ||--o{ reminder_receipts : "mỗi thiết bị"
    reminder_receipts ||--o{ reminder_attempts : "tối đa 3"

    notification_settings {
        uuid user_id PK
        boolean daily_reminder_enabled
        varchar reminder_time "HH:mm"
        boolean review_reminder_enabled
    }
    device_tokens {
        uuid id PK
        uuid user_id FK
        varchar fcm_token
        int generation
    }
    reminder_events {
        uuid id PK
        uuid user_id FK
        varchar kind
        date business_date
    }
    reminder_receipts {
        uuid event_id PK
        uuid device_id PK
        int generation PK
        varchar state
        int attempt_count
    }
    reminder_attempts {
        uuid id PK
        uuid event_id FK
        uuid device_id FK
        int number
        varchar outcome
    }
```

## Mô tả bảng

| Bảng | Nội dung | Quy tắc cần nhớ |
|---|---|---|
| `levels` | 3 cấp độ A1, A2, B1 | |
| `topics` | 9 chủ đề, 3 chủ đề mỗi Level | `theme_key` quyết định hình nền và icon trên app |
| `lessons` | Mỗi Topic có đúng 1 Lesson | |
| `activities` | 45 Round | ID của Round trong API chính là `activities.id` |
| `vocabularies` | 90 từ | Cặp `topic_id`, `level_id` phải khớp với bảng `topics` |
| `grammar_lessons` | 6 bài ngữ pháp | |
| `questions` | 774 câu hỏi của mọi nguồn | `source` cho biết câu thuộc Round, Vocabulary Quiz hay Grammar. Mỗi câu chỉ có đúng một khóa ngoại tương ứng |
| `users` | Tài khoản, Level đang chọn, streak | Tăng `auth_version` làm mọi token cũ hết hiệu lực |
| `user_topic_progress`, `user_round_progress` | Trạng thái, điểm và sao cao nhất | Điểm và sao không bao giờ giảm |
| `user_vocabulary_progress` | Trạng thái từng từ và lịch ôn | `stability` và `difficulty` luôn cùng có hoặc cùng trống |
| `review_logs` | Mỗi lần chấm thẻ là một dòng | Chỉ thêm, không sửa hoặc xóa |
| `quiz_attempts`, `quiz_answers` | Lịch sử Vocabulary Quiz và Grammar Quiz | |
| `password_reset_requests` | Yêu cầu đặt lại mật khẩu | Chỉ lưu giá trị băm của mã OTP và token |
| `notification_settings` | Giờ nhắc và hai công tắc | Chưa có dòng nghĩa là đang dùng mặc định |
| `device_tokens` | Token FCM của từng thiết bị | Mỗi token chỉ thuộc một tài khoản |
| `reminder_events`, `reminder_receipts`, `reminder_attempts` | Sổ theo dõi thông báo đã gửi | Mỗi người có tối đa một sự kiện nhắc mỗi loại mỗi ngày |

**Hai bảng cố ý không có:**

- `answers`: đáp án nằm trong `questions.payload`. Backend bỏ đáp án trước khi gửi câu hỏi cho app.
- `user_progress`: số liệu tổng hợp được tính từ các bảng tiến độ khi cần, nên không thể lệch với dữ liệu gốc.

## Migration

Chạy trong `backend/`:

```powershell
.venv\Scripts\python.exe -m alembic upgrade head     # cập nhật lên bản mới nhất
.venv\Scripts\python.exe -m alembic current          # xem bản hiện tại
.venv\Scripts\python.exe -m alembic revision --autogenerate -m "mô tả thay đổi"
```

- Đọc lại file sinh tự động trước khi dùng: Alembic không thấy mọi ràng buộc `CHECK`.
- Khai báo revision mới trong `tests/schema_history.py`, nếu không test sẽ báo lỗi.
- Không hạ cấp qua bản FSRS khi đã có lượt ôn: lệnh sẽ dừng để giữ lịch sử ôn.

## Dữ liệu học

`backend/app/seeds/content_package.json` chứa toàn bộ nội dung học: 3 Level, 9 Topic, 45 Round, 90 từ, 6 bài ngữ pháp và 774 câu hỏi. Mọi dòng có UUID cố định.

```powershell
.venv\Scripts\python.exe -m app.seeds.content_package --load     # nạp vào database trống
.venv\Scripts\python.exe -m app.seeds.content_package --check    # so sánh, chỉ đọc
```

Cách dựng lại gói sau khi sửa nội dung: [running-tests.md](../backend/running-tests.md#gói-nội-dung-học).

`backend/scripts/data/round4_meanings.json` là bản nháp nghĩa tiếng Việt của 45 câu Round 4. Không có chương trình nào đọc file này; nó chỉ để đối chiếu khi biên soạn.

## Sao lưu

Database production được sao lưu lúc 02:30 mỗi đêm. Cách kiểm tra và khôi phục: [deploy-runbook.md](../backend/deploy-runbook.md).
