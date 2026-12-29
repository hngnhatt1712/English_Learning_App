# English Learning App — API Contract 

| | |
|---|---|
| **Trạng thái** | **v1.8.0 — User chốt F1–F10 (FSRS-6) ngày 2026-12-22, G1–G4 và H1–H3 ngày 2026-12-23, H2 mới và I1–I2 ngày 2026-12-24, xem §1.3.** Phần đánh dấu 🚧 là thiết kế đã chốt nhưng **chưa triển khai**; backend FSRS không còn phần nào như vậy, chỉ còn DTO và màn hình Android (§11.5). Từ FSRS-BE-04, `POST /flashcards/review` chạy FSRS-6 và quay về SM-2 được bằng `SRS_ALGORITHM` (§9.4.7). Từ FSRS-BE-05, API trả mức nhớ, khoảng ôn lại và chi tiết trí nhớ của từ. Từ FSRS-BE-06, có API mô phỏng. Từ S11-BE-07, `register` và `login` có giới hạn số lượt (§7.2). Chưa có Git PR/approve/merge cho v1.6.0 đến v1.8.0 (§12).<br>**Nền v1.5.4 — đã review kỹ thuật và chốt nội dung Sprint 10 ngày 2026-12-06 theo ủy quyền trực tiếp của User ở S10-BE-13.** Canonical health là GET /health tại root; /api/v1 dành cho nghiệp vụ. Receipt tại docs/backend/sprint-10-be13-review-runtime.md. Không gán phê duyệt của Backend/Android teammate, không tuyên bố Git PR đã mở/approve/merge. Quy trình Git ở §12 chưa được thực hiện. §16.6 và changelog cũ là lịch sử. |
| **Owner** | Project Leader (merge thay đổi sau khi cả Backend Dev và Android Dev review) |
| **Áp dụng cho** | Backend (FastAPI + Pydantic v2 + SQLAlchemy) · Android (Kotlin + Retrofit + Kotlin Serialization) |

> **Nguyên tắc vàng:** File này là **Single Source of Truth** cho giao tiếp Android ⟷ Backend. Code và Swagger phải khớp file này. Nếu code và file này mâu thuẫn → **sửa code**, hoặc mở PR đổi contract (mục 12). Không ai tự ý "lách" trong code.
>
> **Quan hệ với task.md:** danh sách endpoint của task.md là nền; contract này chốt chi tiết request/response và **bổ sung các endpoint còn thiếu** (đánh dấu ➕). Những chỗ contract khác task.md được liệt kê ở mục 1.2 và 16 — task.md cần cập nhật theo.

---

## Mục lục

1. [Quyết định đã chốt](#1-quyết-định-đã-chốt)
2. [Quy ước chung](#2-quy-ước-chung)
3. [Response Envelope & Lỗi](#3-response-envelope--lỗi)
4. [Authentication & Bảo mật](#4-authentication--bảo-mật)
5. [Danh mục endpoint](#5-danh-mục-endpoint)
6. [Shared Models](#6-shared-models)
7. [Chi tiết endpoint](#7-chi-tiết-endpoint)
8. [Question & Answer schema](#8-question--answer-schema)
9. [Business rules do Backend sở hữu](#9-business-rules-do-backend-sở-hữu)
10. [Hướng dẫn implement — Backend](#10-hướng-dẫn-implement--backend-fastapi)
11. [Hướng dẫn implement — Android](#11-hướng-dẫn-implement--android-kotlin)
12. [Quy trình thay đổi contract](#12-quy-trình-thay-đổi-contract)
13. [Lộ trình endpoint theo Sprint](#13-lộ-trình-endpoint-theo-sprint)
14. [Checklist review PR](#14-checklist-review-pr)
15. [Open items](#15-open-items)
16. [Việc cần cập nhật ở task.md & ERD](#16-việc-cần-cập-nhật-ở-taskmd--erd)

---

## 1. Quyết định đã chốt

### 1.1. Quyết định kiến trúc API

| # | Chủ đề | Quyết định | Lý do |
|---|---|---|---|
| D1 | Base path | `/api/v1` cho nghiệp vụ; **GET `/health` là ngoại lệ tại root**, không alias `/api/v1/health` | User chốt S10-BE-13; khớp route hiện có |
| D2 | Định dạng JSON | **camelCase** cho body **và query param**; Python snake_case nội bộ + alias | 1 convention cho 2 phía |
| D3 | ID | **UUID string** cho mọi resource; field luôn tên `id`, FK tên `xxxId` | Nhất quán |
| D4 | Envelope | `{ status, message, data, error }` cho **mọi** response (trừ `204`) | 1 parser phía Android |
| D5 | HTTP 204 | **Chỉ** cho `DELETE`. Status/data của hành động theo endpoint ở §5/§7: logout/device-token/reset-password trả `200` + `data:null`; change-password/submit/check/review trả DTO tương ứng | Không áp data:null lên endpoint đã quy định object |
| D6 | Validation error | HTTP **422** + `error.errors[]` | Mặc định FastAPI |
| D7 | Token | **Chỉ access JWT, hết hạn 7 ngày.** Không refresh token ở MVP. Hết hạn → 401 → về Login | Khớp task.md (chỉ "sinh JWT access token"); 2 người, tránh thêm bảng/luồng. Thêm `refreshToken` sau là non-breaking |
| D8 | Đăng nhập | `identifier` = email **hoặc** username (chứa `@` → email) | Khớp task.md |
| D9 | Chấm điểm | **100% server-authoritative.** Public DTO câu hỏi ẩn đáp án. `check`/`submit` chỉ trả đáp án cho dạng có quy định feedback ở 6.10. Với Matching, cả hai endpoint chỉ trả kết quả đúng/sai. Giới hạn của `check` stateless xem 4.4 | Plan §7.1 |
| D10 | Mô hình chấm | **Stateless:** `GET` lấy câu hỏi → (tùy chọn) `POST /questions/{id}/check` để feedback từng câu → `POST .../submit` nộp **cả bài một lần** | Khớp task.md (`/rounds/{id}/submit`), đơn giản hơn session |
| D11 | Round = Activity | `roundId` = `activities.id` (tên API: **Round**; tên bảng DB: `activities`). **MVP: mỗi Topic có đúng 1 Lesson, mỗi Lesson có đúng 5 Round** (= 45 Round) ⚠️ | Task.md nói "ít nhất 1 Lesson" nhưng unlock/Progress chỉ đúng khi 1 Topic = 1 Lesson |
| D12 | Round 1 (learn) | Swipe gọi `vocabulary-action` ngay từng thẻ; cuối Round gọi `submit` với `answers: []`. Server đạt 100% (3⭐) nếu **không còn từ nào ở trạng thái `new`** ⚠️ | Giữ tiến độ khi thoát giữa chừng, Device Sync |
| D13 | `translate` / `sentence_order` | `translate` nhận **một trong hai** cách trả lời: chuỗi token từ word bank hoặc text gõ bàn phím. `sentence_order` dùng chuỗi token. Cách kiểm input và chấm ở 8.3 | Backend chấm theo `acceptedSequences` hoặc `acceptedAnswers` |
| D14 | Chọn Level | Lần đầu (`selectedLevelId = null`) chọn **bất kỳ** Level; sau đó chỉ chọn Level đã mở. Level 1 luôn mở ⚠️ | Plan module 3 |
| D15 | Múi giờ | **Cố định `Asia/Ho_Chi_Minh`** (config backend) để tính ngày học/streak/`nextReviewAt`. Không thêm cột timezone | Giảm thay đổi schema; user VN |
| D16 | Nội dung học | MVP: user **chỉ đọc**; nội dung nạp bằng **seed script**. Admin API là P1 | Plan: không Admin ở MVP |
| D17 | Cache / Rate limit | Không Redis. Rate limit **đã triển khai cho `register` và `login`** (S11-BE-07, §7.2), đếm trong bộ nhớ của backend; các endpoint khác chưa giới hạn | Tránh over-engineering |
| D18 | `message` | Tiếng Anh, chỉ cho dev/debug. **Android hiển thị theo `error.type`**, không hiển thị `message` trực tiếp | Tách UI khỏi backend |
| D19 | Lưu câu hỏi | **Không có bảng `answers`.** Options và đáp án đúng nằm trong `questions.payload` (JSONB), validate bằng Pydantic khi seed (mục 16.2). Câu trả lời **của user** chỉ lưu ở `quiz_answers` (quiz); Round không lưu từng câu | Đáp án luôn đọc cùng câu hỏi; mỗi `type` có shape khác nhau, bảng quan hệ không biểu diễn gọn |
| D20 | Tiến độ tổng hợp | **Không có bảng `user_progress`.** Tổng sao, % Level, thống kê **tính từ** `user_topic_progress`, `user_round_progress`, `user_vocabulary_progress`, `quiz_attempts`; streak lưu ở `users` | Tránh dữ liệu trùng lặp phải đồng bộ (Device Sync cần 1 nguồn sự thật) |
| D21 | Mẫu số chấm điểm | **Round & Grammar quiz: bộ câu cố định** (chọn khi seed; mỗi lần `GET` chỉ xáo thứ tự câu/đáp án) ⇒ `totalQuestions` cố định, câu thiếu tính sai. Với Round, đếm theo đơn vị chấm ở 9.1. **Vocabulary Quiz** (lấy mẫu ngẫu nhiên): `totalQuestions = answers.length`, `5 ≤ answers.length ≤ 20`, `questionId` phải thuộc kho câu của Topic và không trùng; vi phạm ⇒ `422` | Submit là stateless nên server không biết đã phát bao nhiêu câu; không chốt mẫu số thì nộp 1 câu đúng = 100% |
| D22 | Level đã học không bị khóa lại | Level `unlocked` cũng khi user **đã có tiến độ** trong Level đó (9.2) | Trạng thái Level là suy ra; thiếu quy tắc này thì chọn nhảy Level rồi đổi Level sẽ khóa mất Level đã học |
| D23 | Nội dung học mỗi Topic | **Mỗi Topic có đúng 10 Vocabulary.** Round 1 = 10 `learn_card` (mỗi từ một thẻ). Round 2 = **10 câu: 5 `multiple_choice` + 5 `picture_choice`**, mỗi từ đúng một câu (5 từ dùng cho `picture_choice` phải minh họa được bằng ảnh). Mỗi Vocabulary **bắt buộc** có `word`, `partOfSpeech` (≠ `other`), `phonetic`, `meaning` (tiếng Việt), `audioUrl`; 5 từ dùng cho `picture_choice` bắt buộc có `imageUrl`. Seed validator từ chối dữ liệu vi phạm (16.3) | Round 2 có 10 câu ⇒ ngưỡng 70/80/100% tương ứng 7/8/10 câu đúng; Android luôn có phiên âm và icon nghe để hiển thị |
| D24 | Lưu & phục vụ media | File ảnh/âm thanh nằm trong `app/static/media/`; static root `app/static` dự kiến mount tại `/static`. **DB lưu đường dẫn tương đối với static root**, bắt đầu `media/`, không có `/` đầu; `MEDIA_BASE_URL` là URL tuyệt đối tới static root, kết thúc `/` (quy tắc và ví dụ ở 2.3). Backend ghép khi serialize ⇒ response vẫn là URL tuyệt đối, không sửa payload ORM hay ghi URL tuyệt đối ngược vào DB. **Không dùng URL ngoài** cho media nội dung học. Đổi nội dung ⇒ đổi tên phiên bản (`apple.v1.mp3` → `apple.v2.mp3`) vì client cache theo URL. Chuyển sang CDN = đổi `MEDIA_BASE_URL` + copy file, không đổi contract hay DB | MVP 2 người, dung lượng nhỏ; không phụ thuộc link ngoài có thể chết; `picture_choice` hỏng nếu ảnh mất vì đáp án chính là ảnh |
| C3 | Kho Flashcard (Sprint 8) | §6.12 và §7.7 chốt DTO riêng theo Topic và ngày thêm. Dùng cột ngày thêm nullable đã có từ Sprint 5 | Kho từ cần ngày thêm và tên Topic |
| C6 | Vocabulary đã học (Sprint 9) | `ProgressDto.vocabulary.learned` = số từ của user có `status != new`, gồm `skipped`; khác `inFlashcard` (§7.9) | Đồng bộ yêu cầu task.md, không xóa các bộ đếm hiện có |
| C8 | `intervalPreview` (P1 → **P0**, 2026-12-22) | Khoảng ôn lại dự kiến theo từng rating, server tính (§6.8, §7.7). FSRS-BE-05 ✅ | Hiện khoảng ôn dưới 4 nút đánh giá |

### 1.2. Endpoint bổ sung so với danh mục ban đầu của task.md

| ➕ Endpoint | Vì sao bắt buộc |
|---|---|
| `POST /auth/logout` | Gỡ FCM token khi đăng xuất |
| `POST /questions/{questionId}/check` | Feedback đúng/sai **ngay từng câu** (plan Round Engine, Sprint 5) mà không lộ đáp án trong `GET` |
| `GET /vocabulary/quiz` | Cung cấp bộ câu hỏi trước khi nộp Vocabulary Quiz theo Sprint 8 (§7.6) |
| `GET /grammar/{id}` | Lấy nội dung Explanation/Example của bài ngữ pháp |
| `GET /grammar/{id}/quiz` | Lấy câu hỏi Practice/Quiz ngữ pháp |
| `GET /flashcards/{vocabularyId}/memory` | Màn Trí nhớ của từ: đường cong quên và lịch sử ôn (FSRS-BE-05) |
| `POST /flashcards/memory/simulate` | Màn Phòng thí nghiệm trí nhớ: so FSRS-6 với SM-2 (FSRS-BE-06) |

### 1.3. Quyết định FSRS (User chốt 2026-12-22)

Ba đại lượng: **S** (stability) là độ bền trí nhớ tính bằng ngày, sau S ngày khả năng nhớ còn 90%. **D** (difficulty) là độ khó của từ với người học, 1–10. **R** (retrievability) là khả năng còn nhớ tại thời điểm đang xét, 0–1.

| # | Quyết định |
|---|---|
| F1 | Dùng **FSRS-6** với 21 tham số mặc định, mục tiêu nhớ mặc định `0.9` |
| F2 | Số ngày giữa hai lần ôn là hiệu **ngày lịch** `Asia/Ho_Chi_Minh`, không phải số giờ chia 24. Ôn 20:00 hôm nay rồi 08:00 hôm sau là **1 ngày** |
| F3 | Lịch vẫn ghi vào `next_review` = 00:00 giờ Việt Nam của ngày đến hạn. Giữ điều kiện đến hạn `is_in_flashcard = true AND next_review <= now` cho Home, Progress, hàng đợi ôn và thông báo |
| F4 | `again` ⇒ **ôn lại ngay hôm nay**: `interval = 0`, `next_review` = 00:00 hôm nay, thẻ vẫn trong hàng đợi. S và D vẫn cập nhật. Lần đánh giá tiếp theo trong ngày dùng công thức cùng ngày |
| F5 | `mastered` khi S ≥ 21; `review` khi `repetition_count ≥ 2`; còn lại `learning`. Quy tắc tăng/reset `repetition_count` giữ nguyên |
| F6 | Thẻ đã ôn bằng SM-2 được quy đổi sang S, D ở lần đánh giá kế tiếp. Không cập nhật hàng loạt, không đổi `next_review` hiện có |
| F7 | Khoảng ôn tối đa **365 ngày** |
| F8 | Mọi người dùng chung tham số mặc định. Tối ưu tham số chỉ chạy offline để nghiên cứu (`backend/research/fsrs/`, FSRS-BE-07). Lý do: chưa có bằng chứng trên người dùng thật rằng tham số riêng dự đoán tốt hơn, và app chưa có đủ dữ liệu ôn. Kết quả của FSRS-BE-07 là trên dữ liệu giả lập, không thay được bằng chứng này. **Bằng chứng từ FSRS-EV-01** (50 người dùng Anki thật): học từ toàn bộ lịch sử (1.628–62.183 lượt được chấm) thì tham số riêng dự đoán tốt hơn, log loss −0,022 (khoảng tin cậy 95%: −0,037 đến −0,006); chỉ học từ 100, 500, 2.000 hay 10.000 lượt đầu thì chưa mức nào tốt hơn rõ ràng. Quyết định giữ nguyên. Chi tiết: `docs/acceptance/fsrs-ev-01/README.md` |
| F9 | Biến môi trường `SRS_ALGORITHM` nhận `fsrs` hoặc `sm2`, mặc định `fsrs`. Giữ `ease_factor`, `interval`, `repetition_count` để quay lui được |
| F10 | Backend tính toàn bộ. Android chỉ hiển thị giá trị server trả |

**Bổ sung khi nối FSRS vào luồng đánh giá thẻ (User chốt 2026-12-23, FSRS-BE-04):**

| # | Quyết định |
|---|---|
| G1 | Khi chạy `fsrs`, vẫn cập nhật `ease_factor` theo đúng quy tắc SM-2 (§9.4.8), để quay lui không bị lệch |
| G2 | Khi chấm thẻ ở chế độ `sm2`, đặt `stability` và `difficulty` về NULL. Khi bật lại `fsrs`, thẻ được quy đổi lại theo §9.4.6 |
| G3 | Đồng hồ server lùi (`now < last_reviewed`): `POST` trả `500` an toàn theo O16; `GET` coi như 0 ngày đã qua |
| G4 | Dưới `fsrs`, đánh giá `again` thì `status` **luôn** là `learning`, kể cả khi S sau đánh giá vẫn ≥ 21. Quy tắc này xét trước F5. Lý do: quên trong cùng ngày chỉ giảm một phần S (162,86 còn 41,36), nếu chỉ xét S thì từ vừa quên bị tính là thành thạo |

**Bổ sung cho phần đọc mức nhớ (User chốt 2026-12-23, FSRS-BE-05):**

| # | Quyết định |
|---|---|
| H1 | `memoryLevel` xét trên `retrievability` **đã làm tròn 4 chữ số**, đúng con số trả cho client. Thay quy tắc cũ "xét trên R chưa làm tròn". Lý do: R = 0,89996 trả ra là 0,9; nếu xét số gốc thì màn hình hiện "90%" cạnh mức `fair` |
| H2 | *(Sửa 2026-12-24, FSRS-BE-06.)* Với thẻ đã từng ôn, "vừa bấm Quên" ⇔ `interval = 0` nếu đã có S, D; ⇔ `repetition_count = 0` nếu là thẻ SM-2 chưa quy đổi (S, D là NULL). Không đọc `review_logs`. Quy tắc cũ dùng `repetition_count = 0` cho mọi thẻ nên coi từ vừa bấm Khó là "Sắp quên" |
| H3 | Thẻ có dữ liệu không nhất quán không làm hỏng danh sách: các field mới của riêng thẻ đó là `null`, các thẻ khác bình thường |

**Bổ sung cho kho từ và API mô phỏng (User chốt 2026-12-24, FSRS-BE-06):**

| # | Quyết định |
|---|---|
| I1 | `GET /flashcards` trả thêm `intervalDays` (§6.12), để kho từ phân biệt "Cần ôn lại hôm nay" với "Sắp quên" |
| I2 | API mô phỏng: khi lịch SM-2 vượt phạm vi tính được, `easeFactor`, `intervalDays`, `nextReviewDay` của SM-2 là `null` từ lượt đó trở đi. Request vẫn hợp lệ và trả `200`; phần FSRS luôn đầy đủ (§7.7) |

Quy tắc và công thức ở §9.4, API ở §7.7, hiển thị Android ở §11.5, lưu trữ ở §16.7.

**Trạng thái triển khai** (tại 2026-12-24):

| Phần | Task |
|---|---|
| Cột `stability`, `difficulty`, bảng `review_logs` | FSRS-BE-03 ✅ migration `e7b31f5c9a48` |
| FSRS trong `POST /flashcards/review`, cờ `SRS_ALGORITHM`, ghi log (response giữ nguyên cấu trúc) | FSRS-BE-04 ✅ |
| `memory`, `memoryLevel` trong response `POST /flashcards/review`; `retrievability`, `memoryLevel`, `intervalPreview` ở hai GET; `GET /flashcards/{vocabularyId}/memory` | FSRS-BE-05 ✅ |
| `POST /flashcards/memory/simulate`; `intervalDays` ở kho từ; H2 mới | FSRS-BE-06 ✅ |
| DTO và màn hình Android (§11.5) 🚧 | FSRS-AND-01 → 06 |

---

## 2. Quy ước chung

### 2.1. URL & Method

- Base URL nghiệp vụ dev: `http://10.0.2.2:8000/api/v1` (emulator) · prod: `https://<domain>/api/v1`. **Ngoại lệ system health:** canonical `GET /health` tại root cùng origin, ví dụ `http://10.0.2.2:8000/health`; không thêm `/api/v1` và không có alias `/api/v1/health`.
- Resource là danh từ, kebab-case. **Chỉ dùng đúng path ở mục 5**; không tự tạo path mới.
- Dữ liệu của user hiện tại **không đặt `userId` trên URL**, lấy từ token. *(chống BOLA — OWASP API1)*

| Method | Ý nghĩa | Status thành công |
|---|---|---|
| `GET` | Đọc | `200` |
| `POST` | Hành động / nộp bài | `200` (không có `201` ở MVP — không có endpoint nào tạo resource công khai ngoài `register`) |
| `POST /auth/register` | Tạo tài khoản | `201` |
| `PUT` | Cập nhật (xem ghi chú từng endpoint) | `200` |
| `DELETE` | Xóa | `204` (không body) — *MVP chưa có endpoint DELETE nào; quy tắc để dành cho sau* |

### 2.2. Headers

| Header | Chiều | Bắt buộc | Mô tả |
|---|---|---|---|
| `Authorization: Bearer <accessToken>` | Request | Mọi endpoint trừ nhóm Public (4.3) | |
| `Content-Type: application/json` | Request | Khi có body | |
| `X-Request-Id` | Request | Không | Client có thể tự sinh; nếu không backend sinh |
| `X-Request-Id` | Response | **Luôn có** | Trùng `error.traceId` khi lỗi. Android ghi log khi báo lỗi |
| `Retry-After` | Response | Khi `429` | Số giây |

### 2.3. Kiểu dữ liệu

| Loại | Quy tắc | Ví dụ |
|---|---|---|
| Tên field | camelCase | `createdAt`, `orderIndex` |
| Date-time | ISO 8601 **UTC có `Z`** | `"2026-10-04T10:30:00Z"` |
| Date (không giờ) | `YYYY-MM-DD` theo `Asia/Ho_Chi_Minh`, **chỉ** dùng cho `lastLearningDate` | `"2026-10-04"` |
| Time of day | `HH:mm` 24h (giờ `Asia/Ho_Chi_Minh`) | `"20:00"` |
| Boolean | `true/false` — không `"true"`, không `1` | |
| Number | Là number, không là string. Phần trăm `0–100`. **Ngoại lệ:** `retrievability`, `predictedRetrievability` và `targetRetention` là xác suất `0–1` (FSRS) | `83.3`, `0.8826` |
| Enum | **lowercase snake_case** string | `"in_flashcard"` |
| URL media | URL tuyệt đối, hoặc `null`. **Production: `https`**; dev (emulator) được phép `http://10.0.2.2:8000` và bản debug Android cho phép cleartext tới host này (D24) | |

**Quy ước media nội bộ (D24):** áp dụng cho `vocabularies.image_url/audio_url`, `questions.image_url/audio_url` và mọi media trong `questions.payload`, gồm `picture_choice.options[].imageUrl` và `matching.left/right[].imageUrl`. Key payload như `imageUrl` giữ nguyên; giá trị nội bộ là đường dẫn tương đối, response vẫn trả URL tuyệt đối.

- Đường dẫn DB dùng `/` trên mọi hệ điều hành, bắt đầu `media/`; không chứa scheme/host, ổ đĩa Windows, backslash hoặc phân đoạn `.`/`..`. Không lưu `/static/...` hay `app/static/...` trong DB.
- `MEDIA_BASE_URL` đổi theo môi trường, luôn là URL tuyệt đối tới static root và kết thúc `/`; ghép với đường dẫn DB không được mất/lặp `static/media`. Không hardcode host vào dữ liệu. Production dùng HTTPS; dev emulator dùng host HTTP đã quy định.
- Media nullable vẫn trả `null`, không ghép base với `null`. Riêng `VocabularyDto.audioUrl` và `phonetic` bắt buộc có theo D23/6.7. NOT NULL chỉ bảo đảm không NULL; nội dung không rỗng và file thật do validator/seed kiểm tra.
- Khi serialize phải tạo dữ liệu output riêng; không biến đổi payload ORM hoặc ghi URL tuyệt đối ngược vào DB. Quy ước này chưa đồng nghĩa đã triển khai config, static mount, serializer, file media hoặc Android cleartext config.

| Thành phần | Ví dụ đối chiếu |
|---|---|
| File trên backend | `app/static/media/audio/apple.v1.mp3` |
| Mount static dự kiến | `app/static` → `/static` |
| Giá trị lưu DB | `media/audio/apple.v1.mp3` |
| `MEDIA_BASE_URL` dev | `http://10.0.2.2:8000/static/` |
| `MEDIA_BASE_URL` production | `https://<domain>/static/` |
| URL trả Android dev | `http://10.0.2.2:8000/static/media/audio/apple.v1.mp3` |

### 2.4. Quy tắc null / rỗng (quan trọng cho Kotlin)

1. **Mọi field của response luôn xuất hiện** — không bao giờ bị bỏ vắng; không có dữ liệu → `null`. *(Ngoại lệ: field riêng của từng `type` trong `QuestionDto`/`AnswerDto` ở mục 8 và `pairResults` chỉ có trong kết quả submit Matching ở 6.10.)*
2. Field có thể `null` ghi là **`T | null`** → Android khai báo `val x: T?`.
3. Mảng rỗng là `[]`. Riêng `QuestionDto.wordBank` của `fill_blank` có thể là `null` theo 8.2.
4. `null` là `null` — không dùng `""`, `{}`, `0`, `"null"` để biểu diễn "không có".
5. Request `PUT /profile`: field không gửi = không đổi. Gửi `null` cho **bất kỳ** field nào ⇒ `422` (`username` không nullable; `selectedLevelId` không thể bỏ chọn). Backend phân biệt "không gửi" và `null` bằng `model_fields_set`.
6. Android **phải** bật `ignoreUnknownKeys = true` ⇒ Backend được phép **thêm field mới** mà không coi là breaking.

### 2.5. Phân trang (offset-based)

```
GET /resource?page=1&limit=20
```

| Param | Mặc định | Ràng buộc |
|---|---|---|
| `page` | `1` | `>= 1` (1-based) |
| `limit` | `20` | `1 … 100` — **vượt 100 ⇒ 422** (OWASP API4) |
| `sort` | tùy endpoint | whitelist; tiền tố `-` là giảm dần; giá trị ngoài whitelist ⇒ **422** `INVALID_ENUM` |

```json
{ "status": true, "message": "OK",
  "data": { "items": [], "total": 0, "page": 1, "limit": 20, "totalPages": 0 },
  "error": null }
```

`totalPages = ceil(total / limit)` do backend tính; `items` luôn là mảng.
Danh sách **cố định, nhỏ** (levels, topics, rounds…) **không phân trang**, `data` là `{ "items": [...] }`.

---

## 3. Response Envelope & Lỗi

### 3.1. Envelope duy nhất

```json
{ "status": true, "message": "Round submitted", "data": { }, "error": null }
```

| Field | Kiểu | Ghi chú |
|---|---|---|
| `status` | `boolean` | `true` = thành công |
| `message` | `string` | Mô tả ngắn tiếng Anh (D18) |
| `data` | `object \| null` | Payload khi thành công; `null` khi lỗi hoặc endpoint dạng hành động |
| `error` | `object \| null` | `null` khi thành công |

### 3.2. Error object

```json
{
  "status": false,
  "message": "Validation Error",
  "data": null,
  "error": {
    "type": "validation-error",
    "detail": "One or more fields failed validation",
    "traceId": "9b1f3c2e-6a3d-4f0a-8b58-0c2f4d1d7a11",
    "errors": [
      { "field": "password", "message": "Must be at least 8 characters", "code": "MIN_LENGTH" }
    ]
  }
}
```

| Field | Kiểu | Ghi chú |
|---|---|---|
| `error.type` | `string` | **Khóa để Android branch logic/UI** (bảng 3.3) |
| `error.detail` | `string` | Mô tả cụ thể, **không chứa stack trace/thông tin nội bộ** |
| `error.traceId` | `string` | = header `X-Request-Id` |
| `error.errors` | `array \| null` | Chỉ có giá trị với `validation-error`, còn lại `null` |
| `error.errors[].field` | `string` | Dot-notation, bỏ tiền tố `body` (vd. `answers.0.questionId`) |
| `error.errors[].code` | `string` | `REQUIRED`, `INVALID_FORMAT`, `INVALID_ENUM`, `INVALID_VALUE`, `MIN_LENGTH`, `MAX_LENGTH`, `MIN_VALUE`, `MAX_VALUE` |

### 3.3. Danh mục `error.type` (đóng — thêm mới phải qua PR contract)

| HTTP | `error.type` | Khi nào | Android xử lý |
|---|---|---|---|
| 400 | `bad-request` | Yêu cầu sai về logic nhưng không phải lỗi kiểu/định dạng (MVP chưa có case cụ thể; `sort` ngoài whitelist là `422`) | Báo lỗi chung |
| 400 | `wrong-password` | `currentPassword` sai ở change-password | Gắn lỗi vào ô mật khẩu cũ |
| 400 | `invalid_otp` | Email không tồn tại / không có request đang mở / OTP sai / hết hạn / quá số lần thử ở `/auth/forgot-password/verify-otp` | Báo mã OTP không hợp lệ hoặc đã hết hạn |
| 400 | `invalid_reset_token` | `resetToken` sai / hết hạn / đã sử dụng ở `/auth/reset-password` | Báo phiên đặt lại mật khẩu không hợp lệ hoặc đã hết hạn |
| 401 | `unauthorized` | Thiếu/sai/hết hạn access token | **Xóa session → về Login** |
| 401 | `invalid-credentials` | Sai identifier/mật khẩu ở `/auth/login` | Hiện "Tài khoản hoặc mật khẩu không đúng" |
| 403 | `forbidden` | Không đủ quyền | Báo lỗi chung |
| 403 | `level-locked` / `topic-locked` / `round-locked` | Nội dung chưa mở | Hiện màn khóa |
| 404 | `not-found` | Không có resource **hoặc không thuộc user** (không phân biệt, chống dò ID) | Báo không tìm thấy |
| 405 | `method-not-allowed` | Sai HTTP method (do framework) | Báo lỗi chung |
| 409 | `email-taken` | Email đã đăng ký | Gắn lỗi vào ô email |
| 409 | `username-taken` | Username đã dùng | Gắn lỗi vào ô username |
| 409 | `round-incomplete` | Submit Round 1 khi còn từ chưa swipe | Quay lại thẻ còn thiếu |
| 413 | `payload-too-large` | Body > 1 MB (4.4) | Báo lỗi chung |
| 422 | `validation-error` | Sai định dạng/ràng buộc input | Gắn lỗi theo `errors[].field` |
| 429 | `rate-limited` | Quá nhiều lượt ở `/auth/register` hoặc `/auth/login` (7.2) | Đọc `Retry-After`, backoff |
| 500 | `internal-error` | Lỗi server | Báo lỗi chung + `traceId` |

> ⚠️ **Chỉ** `error.type == "unauthorized"` được coi là "phiên hết hạn". `401 invalid-credentials` ở màn Login **không** được xóa session/điều hướng.
> Mã HTTP khác ngoài bảng không được trả về từ API (trừ lỗi hạ tầng 502/503 do proxy và `503 internal-error` của root health khi DB không sẵn sàng theo §7.1; giữ envelope/traceId).

---

## 4. Authentication & Bảo mật

### 4.1. Token

- **Access token**: JWT HS256, hết hạn **7 ngày**. Payload tối thiểu gồm `sub` (userId), `exp`, `iat` và private claim `av` (credential version của backend). Client lưu và gửi token nguyên vẹn. **Không** nhét email/password vào token.
- Android lưu token trong **DataStore** (khuyến nghị mã hóa bằng Tink). **Cấm** log token/password ở mọi tầng: `HttpLoggingInterceptor` phải `redactHeader("Authorization")` và tắt `BODY` ở bản release.
- Secret ký JWT lấy từ biến môi trường (`.env`), không commit.
- Logout: Android gọi `POST /auth/logout`, **rồi** xóa token local (kể cả khi gọi lỗi).
- Rủi ro đã chấp nhận ở MVP: không thu hồi được token từ xa trước 7 ngày. Giảm thiểu bằng HTTPS bắt buộc + không log token. Nâng cấp lên refresh token = P1, non-breaking.
- **Ngoại lệ — đổi mật khẩu & đặt lại mật khẩu.** S10-BE-10 dùng state `users.auth_version` và private claim `av` của JWT để vô hiệu token cũ, kể cả khi nhiều lần đổi có cùng timestamp. Cập nhật password_hash, password_changed_at UTC và tăng auth_version trong cùng transaction. Dependency đọc state DB hiện tại và trả `401 unauthorized` nếu version không khớp. Token thiếu hoặc sai định dạng av phải đăng nhập lại. Token legacy thiếu claim không được suy thứ tự từ iat cùng giây. Giữ kiểm signature/HS256/exp/iat, thời hạn 7 ngày. `password_changed_at` tiếp tục là timestamp audit. `PUT /auth/change-password` trả `AuthResultDto` chứa token của version mới sau commit thành công. `POST /auth/reset-password` cũng tăng version và giữ `data: null`. Đảm bảo áp dụng cho request xác thực mới sau commit, request đang chạy có thể đã được xác thực trước đó. Nội dung đã chốt theo User ủy quyền S10-BE-13; không tuyên bố Git merge (§12).

### 4.2. Luồng 401 ở Android

```
Request → 401 với error.type = "unauthorized"
  → xóa token (DataStore) → điều hướng Login (clear back stack)
```

### 4.3. Endpoint Public (không cần Bearer)

`GET /health`, `POST /auth/register`, `POST /auth/login`, `POST /auth/forgot-password`, `POST /auth/forgot-password/verify-otp`, `POST /auth/reset-password`. Mọi endpoint còn lại **bắt buộc** Bearer.

### 4.4. Bảo mật bắt buộc

| Rule | Áp dụng |
|---|---|
| Object-level auth | Mọi query dữ liệu user **lọc theo `userId` từ token** |
| Không lộ trường nhạy cảm | Không bao giờ trả `passwordHash`, FCM token |
| Không lộ đáp án | `GET` câu hỏi **không có** `correctAnswer`/`isCorrect`/`explanation` (D9) |
| `check` cũng phải kiểm quyền | `POST /questions/{id}/check` áp **cùng quy tắc mở khóa** như `GET` đã trả câu hỏi đó; chưa mở ⇒ `403` (chống dò đáp án Round chưa mở) |
| Giới hạn tài nguyên | `limit ≤ 100`; body ≤ 1 MB |
| Mật khẩu | Hash bcrypt/Argon2; 8–64 ký tự, có ≥ 1 chữ và ≥ 1 số |
| Đăng nhập | Không phân biệt "identifier không tồn tại" và "sai mật khẩu" |
| Lỗi production | Không trả stack trace; tra bằng `traceId` trong log |
| HTTPS | Production chỉ HTTPS; Android release chặn cleartext (`networkSecurityConfig`) |

> **Giới hạn của check stateless (MVP).** Với các dạng trả `correctAnswer`, user có thể xem đáp án trước khi nộp. Matching chỉ trả đúng/sai cho cặp gửi lên, nhưng server không thể xác minh client đã gửi đầy đủ lịch sử `attempts`. Điểm Matching dựa trên dữ liệu hợp lệ server nhận ở `submit`. Cần xem lại các giới hạn này nếu thêm leaderboard (16.1).

---

## 5. Danh mục endpoint

🔓 = public · 🔐 = cần Bearer · ➕ = bổ sung so với task.md · 🚧 = đã chốt, backend **chưa triển khai** (§1.3). **Các resource nghiệp vụ có tiền tố `/api/v1`; dòng System `GET /health` là ngoại lệ root**. Cột **Pri** theo plan 5.1.

| # | Method | Path | Auth | Mô tả | Status | Pri |
|---|---|---|---|---|---|---|
| | **System** | | | | | |
| 1 | GET | `/health` | 🔓 | Server + DB sống | 200 | P0 |
| | **Auth** | | | | | |
| 2 | POST | `/auth/register` | 🔓 | Đăng ký + trả token | 201 | P0 |
| 3 | POST | `/auth/login` | 🔓 | Đăng nhập | 200 | P0 |
| 4 | GET | `/auth/me` | 🔐 | Kiểm tra phiên (Splash) | 200 | P0 |
| 5 | POST | `/auth/logout` ➕ | 🔐 | Đăng xuất thiết bị (gỡ FCM token) | 200 | P0 |
| 6 | PUT | `/auth/change-password` | 🔐 | Đổi mật khẩu | 200 | P0 |
| 6a | POST | `/auth/forgot-password` ➕ | 🔓 | Yêu cầu gửi mã OTP 6 số qua email | 200 | P1 |
| 6b | POST | `/auth/forgot-password/verify-otp` ➕ | 🔓 | Xác minh OTP, cấp `resetToken` dùng 1 lần | 200 | P1 |
| 6c | POST | `/auth/reset-password` ➕ | 🔓 | Đặt lại mật khẩu bằng `resetToken` | 200 | P1 |
| | **Profile** | | | | | |
| 7 | GET | `/profile` | 🔐 | Hồ sơ + level + tổng sao | 200 | P0 |
| 8 | PUT | `/profile` | 🔐 | Đổi username / chọn Level | 200 | P0 |
| | **Learning content** | | | | | |
| 9 | GET | `/levels` | 🔐 | 3 Level + trạng thái | 200 | P0 |
| 10 | GET | `/topics?levelId=` | 🔐 | Topic theo Level + trạng thái | 200 | P0 |
| 11 | GET | `/topics/{topicId}` | 🔐 | Chi tiết Topic (+ Lesson) | 200 | P0 |
| 12 | GET | `/lessons/{lessonId}` | 🔐 | Lesson + 5 Round + trạng thái | 200 | P0 |
| | **Rounds** | | | | | |
| 13 | GET | `/rounds/{roundId}` | 🔐 | Nội dung Round (câu hỏi, không đáp án) | 200 | P0 |
| 14 | POST | `/rounds/{roundId}/submit` | 🔐 | Nộp bài → điểm, sao, unlock, streak | 200 | P0 |
| 15 | POST | `/rounds/{roundId}/vocabulary-action` | 🔐 | Round 1: swipe Skip / Flashcard | 200 | P0 |
| 16 | POST | `/questions/{questionId}/check` ➕ | 🔐 | Feedback một câu hoặc một cặp Matching (stateless), mở rộng nguồn Vocabulary Quiz ở Sprint 8 | 200 | P0 |
| | **Vocabulary** | | | | | |
| 17 | GET | `/vocabulary` | 🔐 | Danh sách từ vựng | 200 | P0 |
| 18 | GET | `/vocabulary/quiz` ➕ | 🔐 | Lấy câu hỏi Vocabulary Quiz | 200 | P0 |
| 19 | POST | `/vocabulary/quiz/submit` | 🔐 | Nộp Vocabulary Quiz | 200 | P0 |
| | **Flashcard / SRS** | | | | | |
| 20a | GET | `/flashcards` | 🔐 | Kho Flashcard của user (C3) | 200 | P0 |
| 20 | GET | `/flashcards/review` | 🔐 | Thẻ đến hạn ôn | 200 | P0 |
| 21 | POST | `/flashcards/review` | 🔐 | Chấm Again/Hard/Good/Easy | 200 | P0 |
| 21a | GET | `/flashcards/{vocabularyId}/memory` ➕ | 🔐 | Trí nhớ của một từ: S/D/R, đường cong quên, lịch sử (FSRS-BE-05) | 200 | P0 |
| 21b | POST | `/flashcards/memory/simulate` ➕ | 🔐 | Mô phỏng FSRS-6 và SM-2, không đụng tiến độ (FSRS-BE-06) | 200 | P0 |
| | **Grammar** | | | | | |
| 22 | GET | `/grammar` | 🔐 | Danh sách bài ngữ pháp | 200 | P0 |
| 23 | GET | `/grammar/{grammarLessonId}` ➕ | 🔐 | Explanation + Example | 200 | P0 |
| 24 | GET | `/grammar/{grammarLessonId}/quiz` ➕ | 🔐 | Câu hỏi Practice/Quiz | 200 | P0 |
| 25 | POST | `/grammar/quiz/submit` | 🔐 | Nộp Grammar Quiz | 200 | P0 |
| | **Progress / Home** | | | | | |
| 26 | GET | `/progress` | 🔐 | Tổng hợp tiến độ | 200 | P0 |
| 27 | GET | `/home` | 🔐 | Dữ liệu màn Home (1 request) | 200 | P0 |
| | **Notifications** | | | | | |
| 28 | GET | `/notifications/settings` | 🔐 | Cài đặt nhắc học | 200 | P0 |
| 29 | PUT | `/notifications/settings` | 🔐 | Cập nhật cài đặt | 200 | P0 |
| 30 | POST | `/notifications/device-token` | 🔐 | Đăng ký/cập nhật FCM token | 200 | P0 |

**Ánh xạ module backend:** `auth` (2–6) · `users` (7–8) · `levels` (9) · `topics` (10–11) · `lessons` (12) · `rounds` (13–16) · `vocabulary`+`quiz` (17–19) · `spaced_repetition` (20, 20a, 21, 21a, 21b) · `grammar` (22–25) · `progress` (26–27) · `notifications` (28–30).

---

## 6. Shared Models

Android tạo **đúng 1 DTO** cho mỗi model; Backend tạo **đúng 1 Pydantic schema**.

### 6.1. Enums

| Enum | Giá trị |
|---|---|
| `ContentStatus` | `locked`, `unlocked`, `completed` |
| `RoundType` | `learn`, `recognition`, `matching`, `application`, `review` |
| `QuestionType` | `learn_card`, `multiple_choice`, `picture_choice`, `matching`, `fill_blank`, `translate`, `sentence_order`, `sentence_correction`, `sentence_completion` |
| `PartOfSpeech` | `noun`, `verb`, `adjective`, `adverb`, `pronoun`, `preposition`, `conjunction`, `interjection`, `phrase`, `other` |
| `VocabularyStatus` | `new`, `skipped`, `in_flashcard`, `learning`, `review`, `mastered` |
| `SrsRating` | `again`, `hard`, `good`, `easy` |
| `MemoryLevel` | `not_reviewed`, `forgetting`, `fair`, `strong` (quy tắc §9.4.5) |
| `VocabularyAction` | `skip`, `flashcard` |
| `QuizKind` | `vocabulary_quiz`, `grammar_quiz` |

> Enum mới = thay đổi contract. Android phải có giá trị dự phòng `UNKNOWN` khi parse enum lạ (mục 11).

### 6.2. `UserDto`
```json
{
  "id": "uuid",
  "username": "nhat_dao",
  "email": "nhat@example.com",
  "selectedLevelId": "uuid | null",
  "currentStreak": 3,
  "lastLearningDate": "2026-10-04 | null",
  "createdAt": "2026-10-04T10:30:00Z"
}
```
`selectedLevelId = null` ⇒ Splash/Login điều hướng tới Choose Level. `currentStreak` là giá trị **đã hiệu chỉnh khi đọc** (xem 9.3).

### 6.3. `LevelDto`
```json
{
  "id": "uuid", "name": "Beginner (A1)", "description": "string | null", "orderIndex": 1,
  "status": "unlocked", "stars": 7, "maxStars": 45, "topicsCompleted": 0, "topicsTotal": 3
}
```

### 6.4. `TopicDto`
```json
{
  "id": "uuid", "levelId": "uuid", "name": "Greetings", "description": "string | null", "orderIndex": 1,
  "status": "unlocked", "stars": 7, "maxStars": 15,
  "roundsCompleted": 2, "roundsTotal": 5, "progressPercent": 40.0,
  "themeKey": "food"
}
```
`progressPercent = roundsCompleted / roundsTotal × 100`.
`themeKey` (C4): `string`, **luôn có mặt, không `null`**. Giá trị mẫu `food`, `weather`, `fashion`, … hoặc `default` (Topic chưa gán chủ đề). Android dùng để chọn nền/icon trang trí của tab Lesson; **gặp giá trị lạ ⇒ dùng theme `default`** (không coi là lỗi). Thêm giá trị `themeKey` mới **không** phải thay đổi contract. DB: `topics.theme_key` (mục 16).

### 6.5. `LessonSummaryDto`
```json
{ "id": "uuid", "topicId": "uuid", "title": "Greetings", "description": "string | null", "orderIndex": 1 }
```

### 6.6. `RoundDto`
```json
{
  "id": "uuid", "lessonId": "uuid", "roundNumber": 2, "type": "recognition", "title": "Recognition",
  "status": "unlocked", "stars": 2, "bestScorePercent": 83.3, "attempts": 3, "totalQuestions": 10
}
```
`stars` = số sao **tốt nhất đã lưu** (0–3). `bestScorePercent = null` nếu chưa có kết quả đã lưu. `attempts` = số lần nộp đã ghi nhận. `totalQuestions` đếm đơn vị chấm (9.1) cho cả GET Lesson và GET Round. Round 1–2 ghi kết quả theo 7.5.1 từ Sprint 5, mở rộng cùng quy tắc cho Round 3–4 ở Sprint 6.

### 6.7. `VocabularyDto`
```json
{
  "id": "uuid", "topicId": "uuid", "levelId": "uuid",
  "word": "hello", "meaning": "xin chào", "partOfSpeech": "interjection",
  "phonetic": "/həˈloʊ/", "example": "Hello, how are you? | null",
  "imageUrl": "https://… | null", "audioUrl": "https://…",
  "status": "new", "isInFlashcard": false
}
```
`status`/`isInFlashcard` phản ánh **user hiện tại** (`user_vocabulary_progress`; chưa có dòng ⇒ `new`/`false`).
D23: `meaning` là **nghĩa tiếng Việt**; `partOfSpeech`, `phonetic`, `audioUrl` **luôn có giá trị** (không `null`, Android khai báo `String`); `imageUrl` có thể `null` nhưng bắt buộc có với từ dùng ở `picture_choice`. Android hiển thị `partOfSpeech` dạng viết tắt (map phía client, không đổi contract): `noun`→n, `verb`→v, `adjective`→adj, `adverb`→adv, `pronoun`→pron, `preposition`→prep, `conjunction`→conj, `interjection`→interj, `phrase`→phr. `other` không dùng cho nội dung học. Icon âm thanh phát từ `audioUrl`.

### 6.8. `FlashcardDto`
```json
{
  "vocabulary": { "…": "VocabularyDto" },
  "repetitionCount": 2, "intervalDays": 3, "easeFactor": 2.5,
  "lastReviewedAt": "2026-10-04T09:00:00Z | null",
  "nextReviewAt": "2026-10-06T17:00:00Z",
  "retrievability": 0.8826,
  "memoryLevel": "fair",
  "intervalPreview": { "again": 0, "hard": 4, "good": 5, "easy": 8 }
}
```

`lastReviewedAt` có thể là `null`. `nextReviewAt` luôn có giá trị trong DTO ôn tập (§7.7). `intervalDays = 0` là hợp lệ: thẻ chưa ôn, hoặc vừa `again` (F4).

Ba field FSRS (FSRS-BE-05), luôn có mặt trong JSON kể cả khi `null`:

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `retrievability` | number \| null | R hiện tại, 0–1, làm tròn 4 chữ số. `null` khi chưa từng ôn, khi `SRS_ALGORITHM=sm2`, hoặc khi dữ liệu thẻ không nhất quán (H3) |
| `memoryLevel` | `MemoryLevel` \| null | §9.4.5. `null` khi `SRS_ALGORITHM=sm2` hoặc khi dữ liệu thẻ không nhất quán (H3) |
| `intervalPreview` | `IntervalPreviewDto` \| null | Số ngày (int ≥ 0) tới lần ôn sau nếu đánh giá ngay lúc này. FSRS: `again` luôn là `0`; từ chưa từng ôn là `0 / 1 / 2 / 8`. `null` khi có ít nhất một rating không tính được lịch hợp lệ (O16, H3); GET vẫn trả thẻ. Có giá trị ở cả hai chế độ (§9.4.7) |

`easeFactor` chỉ còn phục vụ SM-2 và việc quay lui (F9); Android không hiển thị.

### 6.9. `StreakDto`
```json
{ "current": 3, "lastLearningDate": "2026-10-04 | null", "learnedToday": true }
```

### 6.10. `QuestionResultDto` (kết quả check và submit)
```json
{
  "questionId": "uuid", "isCorrect": false,
  "correctAnswer": { "type": "multiple_choice", "optionId": "o3" },
  "explanation": "Markdown | null"
}
```
`questionId` là UUID của câu hỏi. Với dạng chấm theo câu, `isCorrect` là kết quả của câu đó, `correctAnswer` dùng biến thể `AnswerDto` tương ứng (8.3) và `explanation` có thể là `null`, **ngoại trừ câu Grammar sai: phải có giải thích có nội dung** ở cả check Practice/Quiz và submit Quiz (§7.8, plan module 10).

**Grammar submit (O15, User chốt 2026-12-01):** `results` bao gồm toàn bộ bộ Quiz cố định, mỗi `questionId` đúng một lần, theo UUID tăng dần. Câu thiếu trả `isCorrect=false`, `correctAnswer` chuẩn và `explanation` thật; không giả mạo answer đầu vào và không tạo `QuizAnswer` cho câu thiếu. Coverage này không thay đổi results/history của Vocabulary Quiz hoặc Round.

**Matching (C7)** dùng các trường chung `questionId`, `isCorrect`, `correctAnswer` và `explanation`. Hai trường `correctAnswer` và `explanation` luôn là `null` cho Matching ở cả hai endpoint để giữ cấu trúc chung và bảo đảm không lộ cặp đúng.

| Ngữ cảnh | `isCorrect` | `pairResults` |
|---|---|---|
| `check` | Kết quả của đúng một cặp được gửi | Vắng |
| `submit`, trong `RoundResultDto.results[]` | `true` khi mọi đơn vị của câu đều đúng theo C2 | `[{ leftId, isCorrect }]`, đúng một phần tử cho mỗi `leftId` của câu, kể cả câu bị bỏ qua |

Tên `pairResults` đặt riêng cho kết quả từng cặp để giữ nguyên `results[]` theo câu. `leftId` nhận diện đơn vị chấm bằng ID đã có trong `QuestionDto.left`. Mỗi phần tử chỉ có `leftId` và `isCorrect`, nên client biết mục nào cần sửa qua `questionId` + `leftId`. Ví dụ đầy đủ ở 7.5.

### 6.11. Tên DTO cho các shape còn lại

Mỗi shape dưới đây **phải** dùng đúng tên này ở Pydantic schema và Kotlin DTO (tên class Android = tên schema Backend = tên ở đây). Shape nào đã có tên ở 6.2–6.10 và 7.x (`AuthResultDto`, `RoundResultDto`, `QuizResultDto`…) giữ nguyên.

| Tên | Dùng ở | Nội dung |
|---|---|---|
| `LevelBriefDto` | `ProfileDto.level`, `HomeDto.level` | `{ id, name, stars, maxStars, progressPercent }` (tập con của `LevelDto`) |
| `ProfileDto` | `GET`/`PUT /profile` | Như 7.3 |
| `TopicDetailDto` | `GET /topics/{id}` | `TopicDto` + `lessons: LessonSummaryDto[]` |
| `LessonDetailDto` | `GET /lessons/{id}` | `LessonSummaryDto` + `rounds: RoundDto[]` |
| `RoundDetailDto` | `GET /rounds/{id}` | `RoundDto` + `questions: QuestionDto[]` |
| `VocabularyActionResultDto` | `POST /rounds/{id}/vocabulary-action` | `{ vocabularyId, status, isInFlashcard }` |
| `VocabularyQuizDto` | `GET /vocabulary/quiz` | `{ topicId, totalQuestions, questions }` |
| `QuizResultDto` | `POST /vocabulary/quiz/submit`, `POST /grammar/quiz/submit` | Kết quả quiz, gồm `results: QuestionResultDto[]` và `streak: StreakDto` (§7.6) |
| `GrammarQuizDto` | `GET /grammar/{id}/quiz` | `{ grammarLessonId, mode, totalQuestions, questions }` |
| `FlashcardLibraryItemDto` | Item của `GET /flashcards` | DTO kho từ theo C3 (§6.12) |
| `FlashcardReviewResultDto` | `POST /flashcards/review` | Như 7.7 |
| `IntervalPreviewDto` | `FlashcardDto.intervalPreview` | `{ again, hard, good, easy }`, bốn int non-null |
| `MemoryStateDto` | `FlashcardReviewResultDto.memory`, `FlashcardMemoryDto.memory` | `{ stability, difficulty, retrievability }`, ba number non-null. S nhỏ nhất là 0,001 nên `stability` có thể hiện `0.0` |
| `FlashcardMemoryDto` | `GET /flashcards/{vocabularyId}/memory` | Như 7.7; con: `MemoryCurvePointDto` (`curve[]`), `ReviewHistoryItemDto` (`history[]`) |
| `MemorySimulationRequest` | Body `POST /flashcards/memory/simulate` | `{ targetRetention, reviews: SimulationReviewRequest[] }`; `SimulationReviewRequest { day, rating }` |
| `MemorySimulationDto` | `POST /flashcards/memory/simulate` | `{ targetRetention, fsrs: FsrsSimulationDto, sm2: Sm2SimulationDto }`; `FsrsSimulationDto { reviews, segments }`, `Sm2SimulationDto { reviews }`; con: `FsrsSimulatedReviewDto`, `SimulationSegmentDto` (dùng lại `MemoryCurvePointDto` cho `points[]`), `Sm2SimulatedReviewDto` |
| `GrammarLessonSummaryDto` | item của `GET /grammar` | `{ id, levelId, title, orderIndex, bestScorePercent }` |
| `GrammarLessonDetailDto` | `GET /grammar/{id}` | Như 7.8 |
| `HomeDto` | `GET /home` | Như 7.9, gồm `flashcardCount`; con: `HomeCurrentTopicDto` (`currentTopic`) có `isNew: boolean`, `round: HomeRoundDto \| null`; `HomeRoundDto { id, roundNumber, type }` |
| `ProgressDto` | `GET /progress` | Như 7.9; con: `ProgressLevelDto` (`levels[]`), `ProgressTopicDto` (`levels[].topics[]`), `VocabularyStatsDto` (`vocabulary`), `GrammarStatsDto` (`grammar`), `QuizSummaryDto` (`recentQuizzes[]`) |
| `NotificationSettingsDto` | `GET`/`PUT /notifications/settings` | Như 7.10 |
| `HealthDto` | `GET /health` | Như 7.1 |

### 6.12. `FlashcardLibraryItemDto` (C3)

Item phẳng trong `data.items[]` của `GET /flashcards`. Danh sách trường đầy đủ dưới đây. `levelId` vắng trong payload C3. Mỗi item đã thuộc kho của user đang đăng nhập. Trạng thái và ngày lấy từ dòng progress của user này.

| Field | Kiểu | Nguồn / ý nghĩa |
|---|---|---|
| `id` | UUID string | ID của Vocabulary, dùng làm `vocabularyId` khi gửi rating |
| `topicId` | UUID string | ID Topic của từ |
| `topicName` | string | Tên Topic |
| `word`, `meaning`, `phonetic` | string | Từ, nghĩa tiếng Việt, phiên âm |
| `partOfSpeech` | `PartOfSpeech` | Giá trị chuỗi theo §6.1 và D23 |
| `example` | string \| null | Câu ví dụ |
| `imageUrl` | URL string \| null | Media theo D24 |
| `audioUrl` | URL string | Media theo D24 |
| `addedAt` | datetime string \| null | `added_to_flashcard_at` (UTC có `Z` khi có giá trị) |
| `status` | `VocabularyStatus` | `in_flashcard`, `learning`, `review` hoặc `mastered` |
| `nextReviewAt` | datetime string \| null | `next_review` (UTC có `Z` khi có giá trị) |
| `intervalDays` | int \| null | Khoảng ôn đang lưu, cùng ý nghĩa với `intervalDays` ở §7.7 (`GET /flashcards/{vocabularyId}/memory`): `0` khi vừa `again` dưới `fsrs`; `null` khi chưa từng ôn. Có giá trị ở cả hai chế độ `SRS_ALGORITHM` |
| `retrievability` | number \| null | Như §6.8 |
| `memoryLevel` | `MemoryLevel` \| null | Như §6.8 |

---

## 7. Chi tiết endpoint

> Ví dụ chỉ hiển thị phần `data` ở response thành công, trừ khi minh họa lỗi. Mọi response thực tế **luôn có đủ** `status/message/data/error`.

### 7.1. System

**`GET /health`** 🔓 — canonical tại root, không `/api/v1/health`, không yêu cầu JWT. `200 + ApiResponse[HealthDto]` khi DB đọc được; DB không sẵn sàng giữ `503 internal-error`, data null, đủ error envelope và X-Request-Id/traceId. Health chỉ chứng minh kết nối cơ bản, không chứng minh source/schema/revision/audience đã đúng. HealthDto có đủ service/version/database; version là version service runtime, không phải phiên bản tài liệu contract.
```json
{ "status": true, "message": "OK", "data": { "service": "english-learning-api", "version": "1.2.0", "database": "up" }, "error": null }
```

### 7.2. Auth

**`POST /auth/register`** 🔓 → `201`
```json
{ "username": "nhat_dao", "email": "nhat@example.com", "password": "Passw0rdOK" }
```

| Field | Ràng buộc |
|---|---|
| `username` | 3–30 ký tự, `[A-Za-z0-9_.]`, **không chứa `@`**, duy nhất không phân biệt hoa/thường |
| `email` | email hợp lệ, ≤ 254, duy nhất, lưu lowercase |
| `password` | 8–64 ký tự, ≥ 1 chữ và ≥ 1 số |

`data` (**AuthResultDto**, dùng chung register/login):
```json
{ "accessToken": "eyJ…", "tokenType": "Bearer", "expiresIn": 604800, "user": { "…": "UserDto" } }
```
Lỗi: `409 email-taken` · `409 username-taken` · `422` · `429 rate-limited` (giới hạn theo IP bên dưới).

**`POST /auth/login`** 🔓 → `200`
```json
{ "identifier": "nhat@example.com", "password": "Passw0rdOK" }
```
`identifier` chứa `@` ⇒ tra theo email, ngược lại tra theo username (đều không phân biệt hoa/thường). `data`: `AuthResultDto`. Lỗi: `401 invalid-credentials` · `422` · `429 rate-limited`.

**Giới hạn số lượt của `register` và `login`** (S11-BE-07):

| Áp dụng | Đếm theo | Giới hạn mặc định |
|---|---|---|
| `login` | IP + `identifier` (bỏ khoảng trắng hai đầu, không phân biệt hoa/thường) | 10 lượt trong 60 giây bất kỳ |
| `register` và `login`, tính chung | IP | 60 lượt trong 60 giây bất kỳ |

- Đếm cả lượt thành công và thất bại. Không đếm lượt bị trả `422` hoặc `429`.
- Vượt giới hạn ⇒ `429 rate-limited` kèm `Retry-After` là số giây nguyên (≥ 1). Server chưa kiểm tra tài khoản, nên response giống nhau dù `identifier` có tồn tại hay không.
- Hai mức đổi được bằng biến môi trường. Client chỉ dựa vào `Retry-After`, không tự đếm.

**`GET /auth/me`** 🔐 → `data`: `UserDto`. Dùng ở Splash: `401 unauthorized` ⇒ Login; `selectedLevelId == null` ⇒ Choose Level; ngược lại ⇒ Home.

**`POST /auth/logout`** 🔐 → `200`, `data: null`
```json
{ "fcmToken": "fcm_abc… | null" }
```
Nếu có `fcmToken` ⇒ xóa dòng `device_tokens` tương ứng của user. **Idempotent.** (Token JWT không bị thu hồi — D7.)

**`PUT /auth/change-password`** 🔐 *(P0 — nâng từ P1 theo plan Sprint 10)* → `200`, `data`: **AuthResultDto** *(token mới; token cũ bị vô hiệu — 4.1)*
```json
{ "currentPassword": "Passw0rdOK", "newPassword": "NewPassw0rd1" }
```
Lỗi: `400 wrong-password` · `422`.

**`POST /auth/forgot-password`** 🔓 *(P1)* → `200`
Request:
```json
{ "email": "nhat@example.com" }
```
Response `data` (**ForgotPasswordResultDto**):
```json
{ "retryAfterSeconds": 60 }
```
- `retryAfterSeconds` là hằng số cấu hình (`OTP_RESEND_COOLDOWN_SECONDS = 60`).
- **Luôn trả `200` và cùng một body** bất kể email có tồn tại, đang bị giới hạn tần suất (cooldown 60s hoặc tối đa 5 yêu cầu/giờ/user), hay gửi email gặp lỗi.
- **Không có mã `429` ở luồng này vì chống dò tài khoản (account enumeration).**
- Ghi chú hạn chế đã biết: CAPTCHA ở màn hình quên mật khẩu (nếu có) chỉ là kiểm tra ở phía client, **không phải** biện pháp bảo vệ phía server.
- Lỗi: `422 validation-error` (email sai định dạng).

**`POST /auth/forgot-password/verify-otp`** 🔓 *(P1)* → `200`
Request:
```json
{ "email": "nhat@example.com", "otp": "123456" }
```
Response `data` (**VerifyOtpResultDto**):
```json
{ "resetToken": "opaque_urlsafe_token", "expiresInSeconds": 600 }
```
- `otp` phải đúng 6 chữ số (`^\d{6}$`).
- `resetToken` là chuỗi opaque dùng một lần (không phải JWT), hiệu lực `600` giây (`RESET_TOKEN_TTL_SECONDS`).
- Lỗi:
  - `400 invalid_otp`: dùng chung cho **mọi** thất bại nghiệp vụ (email không tồn tại, không có yêu cầu đang mở, OTP sai, OTP hết hạn, vượt quá 5 lần thử) — cùng một thông điệp và cùng cấu trúc envelope.
  - `422 validation-error`: `otp` không phải 6 chữ số hoặc `email` sai định dạng.

**`POST /auth/reset-password`** 🔓 *(P1)* → `200`, `data: null`
Request:
```json
{ "resetToken": "opaque_urlsafe_token", "newPassword": "NewPassw0rd1" }
```
- `newPassword` áp dụng **đúng quy tắc** của `register` / `change-password` (8–64 ký tự, ≥ 1 chữ cái ASCII và ≥ 1 chữ số ASCII).
- Khi thành công: tiêu thụ nguyên tử `resetToken` (dùng 1 lần), cập nhật `password_hash`, gán `users.password_changed_at = now (UTC)` làm audit và **tăng users.auth_version trong cùng transaction** để vô hiệu hóa mọi access token cũ của user (4.1), đánh dấu consumed cho mọi yêu cầu đặt lại mật khẩu còn mở khác của user. Không tự đăng nhập, không cấp token mới.
- Lỗi:
  - `400 invalid_reset_token`: `resetToken` sai, hết hạn hoặc đã được sử dụng.
  - `422 validation-error`: `newPassword` không hợp lệ hoặc `resetToken` rỗng.

### 7.3. Profile

**`GET /profile`** 🔐
```json
{
  "id": "uuid", "username": "nhat_dao", "email": "nhat@example.com",
  "level": { "id": "uuid", "name": "Beginner (A1)", "stars": 7, "maxStars": 45, "progressPercent": 15.6 },
  "totalStars": 7, "maxStars": 135, "currentStreak": 3, "createdAt": "2026-10-04T10:30:00Z"
}
```
`level = null` nếu chưa chọn Level. Sao toàn hệ thống và sao Level của user phải cùng nguồn/cùng phạm vi với Home và Progress (§7.9); không lấy `totalStars` làm sao của Level đang chọn. Quy tắc này áp dụng cả response của PUT. S9-BE-11 nối các thống kê Profile với snapshot D22: tổng stars/maxStars của mọi Level, còn level.stars/maxStars/progressPercent chỉ thuộc Level đang chọn; maxStars dựa trên nội dung/provider, không cố định hằng số MVP. §16.6 ghi snapshot lịch sử trước Sprint 9.

**`PUT /profile`** 🔐 — **cập nhật một phần**
```json
{ "username": "nhat_new", "selectedLevelId": "uuid" }
```
Cả hai field tùy chọn, **phải có ít nhất 1** (không ⇒ `422`). `data`: `ProfileDto` (như GET). Quy tắc `selectedLevelId`: D14. Lỗi: `409 username-taken` · `403 level-locked` · `404 not-found` · `422`. *(Email không đổi được ở MVP.)*

### 7.4. Levels / Topics / Lessons

**`GET /levels`** 🔐 → `data`: `{ "items": [LevelDto ×3] }` theo `orderIndex`.
Quy tắc `status` Level: mục 9.2. Nếu user **chưa chọn Level** (`selectedLevelId = null`) ⇒ cả 3 Level trả `unlocked` để chọn.

**`GET /topics?levelId=`** 🔐 → `data`: `{ "items": [TopicDto ×3] }` theo `orderIndex`. `levelId` **bắt buộc** (thiếu ⇒ 422). Level chưa mở vẫn trả danh sách, mọi Topic `locked`. Lỗi: `404`.

**`GET /topics/{topicId}`** 🔐 → `data`:
```json
{ "…TopicDto fields…": "…", "lessons": [ { "…": "LessonSummaryDto" } ] }
```
`lessons` có **đúng 1 phần tử** ở MVP (D11); Android dùng `lessons[0].id`.

**`GET /lessons/{lessonId}`** 🔐 → `data`:
```json
{ "…LessonSummaryDto fields…": "…", "rounds": [ "RoundDto ×5 (theo roundNumber)" ] }
```
Topic chưa mở ⇒ `403 topic-locked`. Mỗi `rounds[].totalQuestions` bằng số đơn vị chấm của Round đó (9.1), cùng cách tính với GET Round và submit.

### 7.5. Rounds

**`GET /rounds/{roundId}`** 🔐 → `data`:
```json
{ "…RoundDto fields…": "…", "questions": [ "QuestionDto…" ] }
```
- Round `locked` ⇒ `403 round-locked`.
- Thứ tự câu hỏi và vị trí đáp án **do backend xáo trộn mỗi lần gọi**; `order` là thứ tự hiển thị.
- `learn` (Round 1): `questions` toàn `learn_card` (kèm `vocabulary.status` hiện tại).
- `review` (Round 5): trộn mọi dạng từ Round 1–4 **(không gồm `learn_card`)**.
- Bộ câu của mỗi Round là **cố định** (chọn khi seed, kể cả Round 5): `totalQuestions` không đổi giữa các lần gọi; mỗi lần `GET` chỉ xáo thứ tự câu và vị trí đáp án (D21).
- Xáo trộn không đổi ID hoặc sửa payload trong DB. `order` đánh số hiển thị từ 1 sau khi xáo. Mapper xáo `right` độc lập với `left` (giữ thứ tự `left`) và xáo `tokens` của `translate`/`sentence_order` mỗi lần GET. Kết quả có thể trùng lần gọi trước hoặc trùng thứ tự đáp án do ngẫu nhiên.
- GET dùng DTO riêng (8.2). Payload nội bộ, `correctPairs`, `acceptedSequences`, `acceptedAnswers`, các key `correct*`/`accepted*` khác, `isCorrect` và `explanation` đều vắng ở mọi cấp.
- Sau khi kiểm quyền, Round chưa seed câu hỏi vẫn GET được metadata với `questions: []`, `totalQuestions: 0`. Submit Round rỗng ⇒ `500 internal-error` (nội dung server chưa hợp lệ), không chấm 100% hoặc ghi dữ liệu. Seed validator phải ngăn Round rỗng trong bộ nội dung được xác định là sẵn sàng học.

**`POST /questions/{questionId}/check`** ➕ 🔐 → `200` — *stateless, không ghi DB*
```json
{ "answer": { "type": "multiple_choice", "optionId": "o1" } }
```
`data`: `QuestionResultDto`. `answer.type` phải khớp type câu hỏi (sai ⇒ `422`). `learn_card` không check được ⇒ `422`. Chưa mở ⇒ `403` với `error.type` theo nguồn câu hỏi: Round → `round-locked`, Vocabulary Quiz → `topic-locked`, Grammar → `level-locked`. Dùng cho Round, Vocabulary Quiz, Grammar Practice/Quiz. Với `multiple_choice` / `picture_choice`, option không thuộc câu ⇒ `422 validation-error` (`answer.optionId`, code `INVALID_VALUE`); option hợp lệ nhưng sai ⇒ `200`, `isCorrect = false`. Question không tồn tại ⇒ `404 not-found`. Check không ghi DB, tăng attempts hoặc cập nhật streak.

Sprint 8 thêm nhánh `source = vocabulary_quiz`. Xác định Topic từ `questions.topic_id`, áp dụng cùng quy tắc quyền như GET Quiz (§7.6) trước khi đọc payload để chấm. Topic khóa ⇒ `403 topic-locked`, câu không tồn tại ⇒ `404 not-found`. Dùng bốn dạng câu và validation của §7.6/§8.3. Kết quả theo §6.10, vắng `pairResults`. Round tiếp tục theo quyền Round và C2/C7. Grammar theo lộ trình Sprint 9 (§7.8). Snapshot trước Sprint 8 ở §16.5; rà soát mã nguồn hiện tại ở §16.6.

Ví dụ check Matching (C2). Gửi một cặp trực tiếp trong `answer`. `isCorrect` trong response chỉ áp dụng cho cặp đó.

```json
{
  "answer": { "type": "matching", "leftId": "l1", "rightId": "r2" }
}
```

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "questionId": "8b1dcca7-7d82-4a59-aa2c-7df6b558c06f",
    "isCorrect": false,
    "correctAnswer": null,
    "explanation": null
  },
  "error": null
}
```

Ví dụ hai request check Translate cho cùng một câu. Submit dùng cùng đối tượng `answer` bên trong phần tử `answers[]`. Trong ví dụ này, cả hai request đều khớp đáp án, nên cùng nhận response dưới đây. `correctAnswer` dùng chuỗi token như quy định ở 8.3.

```json
{ "answer": { "type": "translate", "tokenIds": ["t1", "t3"] } }
```

```json
{ "answer": { "type": "translate", "text": "  Good   MORNING!  " } }
```

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "questionId": "ab30f321-a19d-4e92-be97-de198a88332c",
    "isCorrect": true,
    "correctAnswer": { "type": "translate", "tokenIds": ["t1", "t3"] },
    "explanation": null
  },
  "error": null
}
```

**`POST /rounds/{roundId}/submit`** 🔐 → `200`
```json
{
  "answers": [
    { "questionId": "uuid", "answer": { "type": "multiple_choice", "optionId": "o1" } }
  ]
}
```
- `answers` có thể thiếu câu. Mọi đơn vị chấm của câu thiếu tính sai. Với Matching, `pairResults` trả `isCorrect: false` cho từng `leftId` và cả câu có `isCorrect: false`. Nếu đã gửi một phần tử `answer` cho câu Matching, áp dụng validation của `pairs` ở 8.3. `questionId` không thuộc Round hoặc trùng nhau ⇒ `422 validation-error`.
- **Round `learn`**: bắt buộc gửi `answers: []` (không rỗng ⇒ `422 validation-error`, field `answers`, code `INVALID_VALUE`). Server kiểm Vocabulary được tham chiếu bởi `learn_card` của Round; chưa có progress được hiểu là `new`. Còn từ `new` ⇒ `409 round-incomplete`; có ít nhất 1 thẻ và toàn bộ `status != new` ⇒ 100%. Skip và Add đều tính là đã học; toàn `skipped` vẫn hợp lệ.
- Cho phép **làm lại** Round đã `completed` (để cải thiện sao).
- Mỗi lần nộp hợp lệ ⇒ `attempts + 1`; sao & điểm tốt nhất **không bao giờ giảm**.
- Toàn bộ (điểm + progress + unlock + streak) trong **1 transaction** theo 7.5.1.
- GET, submit và vocabulary-action đều kiểm quyền Round; chưa mở ⇒ `403 round-locked`. Backend tự chấm từ payload trong DB và dữ liệu submit. Request chỉ chứa dữ liệu khai báo ở 8.3, các trường kết quả như `isCorrect` và điểm do client gửi bị từ chối với `422`. Với Round 2, option ngoài câu ⇒ `422 validation-error` (`answers.<index>.answer.optionId`, `INVALID_VALUE`). Sai `answer.type` hoặc ràng buộc answer ở 8.3 ⇒ `422 validation-error`.
- Trừ Round 1, `results` gồm đúng một `QuestionResultDto` cho mỗi câu của bộ cố định, kể cả câu thiếu. `results.length` có thể nhỏ hơn `totalQuestions` khi Round có Matching.

`data` (**RoundResultDto**):
```json
{
  "roundId": "uuid",
  "totalQuestions": 10, "correctCount": 8, "scorePercent": 80.0,
  "passed": true, "passThresholdPercent": 70,
  "stars": 2, "bestStars": 2, "bestScorePercent": 80.0, "isNewBest": true, "attempts": 1,
  "results": [ { "…": "QuestionResultDto" } ],
  "unlocks": {
    "nextRoundId": "uuid | null",
    "topicCompleted": false, "nextTopicId": "uuid | null",
    "levelCompleted": false, "nextLevelId": "uuid | null"
  },
  "streak": { "…": "StreakDto" }
}
```
ID khác `null` hoặc cờ `true` trong `unlocks` biểu thị nội dung **vừa** mở hoặc hoàn thành ở lần nộp này. Round 1 trả `results: []`.

Ví dụ submit Matching với fixture nhỏ gồm hai câu, mỗi câu hai cặp. Request bỏ qua câu thứ hai. `l1` được tính sai vì lần thử đầu sai dù cặp cuối đúng. `l2` được chấm theo `pairs` vì chưa có attempt. Tổng cộng đúng 1/4 đơn vị.

```json
{
  "answers": [
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-7df6b558c06f",
      "answer": {
        "type": "matching",
        "pairs": [
          { "leftId": "l1", "rightId": "r1" },
          { "leftId": "l2", "rightId": "r2" }
        ],
        "attempts": [
          { "leftId": "l1", "rightId": "r2" },
          { "leftId": "l1", "rightId": "r1" }
        ]
      }
    }
  ]
}
```

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "roundId": "ef7c2cb3-1543-47a7-890b-f83ca172b25a",
    "totalQuestions": 4,
    "correctCount": 1,
    "scorePercent": 25.0,
    "passed": false,
    "passThresholdPercent": 70,
    "stars": 0,
    "bestStars": 0,
    "bestScorePercent": 25.0,
    "isNewBest": true,
    "attempts": 1,
    "results": [
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-7df6b558c06f",
        "isCorrect": false,
        "correctAnswer": null,
        "explanation": null,
        "pairResults": [
          { "leftId": "l1", "isCorrect": false },
          { "leftId": "l2", "isCorrect": true }
        ]
      },
      {
        "questionId": "c24f0704-8324-4f8f-b1d6-6f7f2a8f6bb7",
        "isCorrect": false,
        "correctAnswer": null,
        "explanation": null,
        "pairResults": [
          { "leftId": "l3", "isCorrect": false },
          { "leftId": "l4", "isCorrect": false }
        ]
      }
    ],
    "unlocks": {
      "nextRoundId": null,
      "topicCompleted": false,
      "nextTopicId": null,
      "levelCompleted": false,
      "nextLevelId": null
    },
    "streak": { "current": 1, "lastLearningDate": "2026-11-23", "learnedToday": true }
  },
  "error": null
}
```

Pha sửa lỗi Matching dùng `questionId` và các mục `pairResults[]` có `isCorrect: false` để xác định lỗi cần sửa. Mỗi lần thử lại gửi `leftId` và `rightId` vừa chọn qua `check`. Pha này dùng kết quả `submit` của pha chính và chỉ gọi `check`, nên điểm, sao, unlock và streak đã lưu giữ nguyên.

**`POST /rounds/{roundId}/vocabulary-action`** 🔐 → `200` (Round 1, mỗi lần swipe)
```json
{ "vocabularyId": "uuid", "action": "flashcard" }
```
`action` ∈ `skip`, `flashcard`. `data`:
```json
{ "vocabularyId": "uuid", "status": "in_flashcard", "isInFlashcard": true }
```
Quy tắc C1 (idempotent; response phản ánh trạng thái thực tế sau xử lý):
- Không có progress ⇒ `new`, `isInFlashcard = false`. Mỗi user–Vocabulary chỉ có một dòng progress.
- `flashcard`: `new/skipped` → `in_flashcard`, `isInFlashcard = true`; khởi tạo SRS mặc định theo 9.4 nếu chưa có; đặt `added_to_flashcard_at = now (UTC)` nếu null. Từ đã `in_flashcard/learning/review/mastered` giữ nguyên trạng thái, SRS và ngày thêm đã có; chỉ bổ sung ngày thêm khi null.
- `skip`: `new` → `skipped`; `skipped` giữ nguyên. Khi `status = in_flashcard` **và** `repetition_count = 0` **và** `last_reviewed IS NULL`, chuyển về `skipped`, `isInFlashcard = false`, `added_to_flashcard_at = null`; reset `repetition_count = 0`, `interval = 0`, `ease_factor = 2.5`, `last_reviewed = null`, `next_review = null`. Giữ dòng progress để ghi nhận đã học.
- Các trường hợp khác giữ nguyên, đặc biệt `learning/review/mastered`, từ đã ôn hoặc `repetition_count > 0`. Không suy luận chưa ôn chỉ từ bộ đếm = 0: rating `again` có thể đặt lại bộ đếm.
- Mỗi rating hợp lệ ghi `last_reviewed` theo §9.4. Sau `again`, `repetition_count` có thể về 0 nhưng `last_reviewed` vẫn có giá trị, nên C1 vẫn bảo vệ lịch sử ôn.
- “Đã học” = `status != new`. `flashcard → skip → flashcard` được phép với từ mới thêm chưa ôn; lần thêm lại đặt ngày thêm mới. Gọi lặp cùng action không reset SRS hoặc ngày thêm.
- Vocabulary không được tham chiếu trong `learn_card` của Round ⇒ `404 not-found`. Round không tồn tại ⇒ `404`; khóa ⇒ `403 round-locked`; Round đã mở nhưng không phải `learn` ⇒ `422 validation-error` (`roundId`, `INVALID_VALUE`). Action ngoài enum ⇒ `422` (`action`, `INVALID_ENUM`).
- Ghi trong một transaction, chống tạo trùng khi request đồng thời. Client gửi tuần tự action cho cùng Vocabulary để Undo không bị request cũ đến muộn ghi đè; idempotency không bảo đảm thứ tự giữa action khác nhau.

### 7.5.1. Ghi tiến độ Round 1–4

Sprint 5 áp dụng cho `learn` và `recognition`. Sprint 6 mở rộng cùng quy tắc cho `matching` và `application`.

- Mỗi lần submit hợp lệ (kể cả fail) tăng `attempts` một lần và ghi streak theo 9.3. `stars` và `scorePercent` thuộc lượt vừa nộp. `bestStars` và `bestScorePercent` là giá trị tốt nhất sau cập nhật. `isNewBest` đúng ở lần ghi điểm đầu tiên hoặc khi điểm vượt kỷ lục.
- Lần đầu pass ghi `status = completed` và `completed_at` theo UTC. Làm lại giữ trạng thái `completed` và thời điểm đạt lần đầu, kể cả khi lượt sau fail.
- Lần đầu pass mở Round kế tiếp cùng Lesson nếu Round đó đang khóa. Chỉ trả `nextRoundId` khi vừa mở. Sprint 6 mở Round 4 sau Round 3 và Round 5 sau Round 4. Hoàn thành Topic/Level thuộc Sprint 7.
- Chấm điểm, ghi progress, unlock và streak nằm trong cùng transaction. Lỗi ở bất kỳ bước nào rollback toàn bộ. Quyền truy cập và progress dùng user hiện tại.

### 7.6. Vocabulary & Vocabulary Quiz

**Quyền Topic chung.** Dùng trạng thái Topic của user từ `topic_service` và snapshot Level theo D22/§9.2. `unlocked` và `completed` đều được truy cập. UUID sai định dạng ⇒ `422 validation-error` (`INVALID_FORMAT`). Với `topicId` chỉ định, Topic không tồn tại ⇒ `404 not-found`, Topic khóa (kể cả do Level khóa) ⇒ `403 topic-locked`. GET Quiz và submit áp dụng cùng quy tắc, check lấy Topic từ câu hỏi (§7.5).

**`GET /vocabulary`** 🔐 → `200`, `data` phân trang `VocabularyDto` theo §2.5.

| Query | Quy tắc |
|---|---|
| `topicId`, `levelId` | UUID tùy chọn. Khi có cả hai, lọc theo giao của hai điều kiện. Kiểm sự tồn tại và quyền của Topic chỉ định trước khi áp `levelId`. `levelId` không tồn tại ⇒ `404 not-found`. Level tồn tại nhưng không có Topic được phép đọc ⇒ danh sách rỗng. Topic được phép đọc nhưng thuộc Level khác với bộ lọc ⇒ danh sách rỗng. |
| `status` | Tùy chọn, thuộc `VocabularyStatus`. Lọc theo trạng thái hiệu lực của user. Dòng Vocabulary chưa có progress có `status = new` và `isInFlashcard = false`, nên xuất hiện cả khi lọc `status=new`. |

| `search` | Tùy chọn, tối đa 50 ký tự. Bỏ khoảng trắng đầu/cuối và bỏ lọc nếu chuỗi sau đó rỗng. So khớp chuỗi con trên `word` hoặc `meaning`, giữ dấu và bỏ qua khác biệt hoa/thường. `%` và `_` là ký tự thường. |
| `sort` | `word` mặc định hoặc `-word`. Sắp `lower(word)` tăng/giảm tương ứng, rồi `vocabularies.id ASC` để ổn định khi trùng từ. |
| `page`, `limit` | Theo §2.5. |

Chỉ lấy từ thuộc Topic được phép đọc, kể cả khi không truyền `topicId`. Các bộ lọc kết hợp bằng AND. `total` đếm sau khi áp quyền và bộ lọc, trước phân trang. Join progress theo `user_id` từ token và giữ từ chưa có progress. Ví dụ `GET /api/v1/vocabulary?status=new&search=hello&sort=word&page=1&limit=20`.

**`GET /vocabulary/quiz`** 🔐 → `200`, `data: VocabularyQuizDto`.

- `topicId` là UUID bắt buộc (vắng ⇒ `422 validation-error`, `REQUIRED`). `count` là số nguyên 5–20, mặc định 10. Giá trị dưới 5 hoặc trên 20 trả `422 validation-error` trên `count` (`MIN_VALUE` hoặc `MAX_VALUE`). Kiểm quyền Topic trước khi đọc kho câu.
- Kho câu là các câu hợp lệ có `source = vocabulary_quiz` và `topic_id` đúng Topic. Hỗ trợ `multiple_choice`, `picture_choice`, `fill_blank`, `translate`. Seed tối thiểu 20 câu hợp lệ mỗi Topic (O12). Kho hợp lệ nhỏ hơn `count` ⇒ `422 validation-error`, `errors[].field = count`, `code = INVALID_VALUE`. Android nhận lỗi theo §3, không cần mã lỗi riêng.
- Chọn ngẫu nhiên đúng `count` câu khác nhau, không lấy lặp. `VocabularyQuizDto` gồm `topicId: UUID`, `totalQuestions: int` và `questions: QuestionDto[]`, cả ba đều non-null. `totalQuestions = questions.length = count`. `order` đánh từ 1 theo thứ tự trả về. Xáo `options`, `tokens` hoặc `wordBank` nếu dạng câu có danh sách tương ứng và danh sách khác `null`. ID và dữ liệu lưu giữ nguyên. Hai lần GET có thể trùng mẫu.
- Dùng `QuestionDto` public theo §8.2 và quy ước media D24. Ở mọi cấp, response chỉ chứa trường public của từng type. `payload` nội bộ, `correct*`, `accepted*`, `isCorrect` và `explanation` đều vắng. GET đọc dữ liệu, không tạo attempt.

Ví dụ `GET /api/v1/vocabulary/quiz?topicId=8b1dcca7-7d82-4a59-aa2c-000000000001&count=5`.

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "topicId": "8b1dcca7-7d82-4a59-aa2c-000000000001",
    "totalQuestions": 5,
    "questions": [
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000011",
        "order": 1,
        "type": "multiple_choice",
        "prompt": "hello",
        "imageUrl": null,
        "audioUrl": null,
        "options": [
          {
            "id": "o2",
            "text": "tạm biệt"
          },
          {
            "id": "o1",
            "text": "xin chào"
          }
        ]
      },
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000012",
        "order": 2,
        "type": "picture_choice",
        "prompt": "handshake",
        "imageUrl": null,
        "audioUrl": null,
        "options": [
          {
            "id": "o2",
            "imageUrl": "https://owla.example/static/media/images/wave.v1.png"
          },
          {
            "id": "o1",
            "imageUrl": "https://owla.example/static/media/images/handshake.v1.png"
          }
        ]
      },
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000013",
        "order": 3,
        "type": "fill_blank",
        "prompt": "Xin chào, bạn có khỏe không?",
        "imageUrl": null,
        "audioUrl": null,
        "sentence": "___, how are you?",
        "wordBank": null
      },
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000014",
        "order": 4,
        "type": "translate",
        "prompt": "Dịch sang tiếng Anh",
        "imageUrl": null,
        "audioUrl": null,
        "sourceText": "Chào buổi sáng!",
        "direction": "vi_to_en",
        "tokens": [
          {
            "id": "t2",
            "text": "morning"
          },
          {
            "id": "t1",
            "text": "Good"
          }
        ]
      },
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000015",
        "order": 5,
        "type": "fill_blank",
        "prompt": "Hẹn gặp lại bạn sau.",
        "imageUrl": null,
        "audioUrl": null,
        "sentence": "See you ___.",
        "wordBank": [
          "later",
          "hello"
        ]
      }
    ]
  },
  "error": null
}
```

Ví dụ kho có 4 câu hợp lệ khi yêu cầu `count=5`. HTTP `422`, header `X-Request-Id: 8b1dcca7-7d82-4a59-aa2c-000000000099`.

```json
{
  "status": false,
  "message": "Validation Error",
  "data": null,
  "error": {
    "type": "validation-error",
    "detail": "One or more fields failed validation",
    "traceId": "8b1dcca7-7d82-4a59-aa2c-000000000099",
    "errors": [
      {
        "field": "count",
        "message": "Not enough questions for requested count",
        "code": "INVALID_VALUE"
      }
    ]
  }
}
```

**`POST /vocabulary/quiz/submit`** 🔐 → `200`, `data: QuizResultDto`.

- Body gồm `topicId: UUID` bắt buộc và `answers: [{ questionId: UUID, answer: AnswerDto }]`. Theo D21, chấp nhận 5–20 phần tử. Mỗi câu được chấm là một đơn vị nên `totalQuestions = answers.length`. Độ dài ngoài khoảng ⇒ `422 validation-error` trên `answers` (`MIN_LENGTH`/`MAX_LENGTH`).
- Mỗi `questionId` phải tồn tại trong đúng kho của Topic và xuất hiện một lần. ID không có trong kho (kể cả sai Topic, sai source, không tồn tại hoặc sai loại câu của Quiz), hoặc ID trùng ⇒ `422 validation-error` trên `answers.<index>.questionId` (`INVALID_VALUE`). Báo ID trùng ở phần tử lặp. Chấp nhận câu hợp lệ trong kho kể cả khi Android không gọi GET hoặc check cho câu đó. Luồng stateless không có quiz session hay ID đề.
- Dùng shape và bộ chấm §8.3. Sai cấu trúc, type không khớp, option/token ID ngoài câu hoặc token ID trùng ⇒ `422 validation-error`, field theo đường dẫn `answers.<index>.answer…`. Từ chối field kết quả do client gửi. Câu trả lời hợp lệ nhưng sai được chấm `isCorrect: false` trong response `200`. Server chấm lại từ payload đã lưu và giữ thứ tự `results[]` theo `answers[]`, đúng một `QuestionResultDto` mỗi câu.
- Mỗi lượt nộp hợp lệ, kể cả fail, lưu đúng một `quiz_attempts` của user, một `quiz_answers` cho mỗi câu và cập nhật streak bằng `streak_service.touch()` trong cùng transaction. Lỗi validation hoặc lỗi ghi rollback toàn bộ. GET và check không ghi lịch sử hay cập nhật streak.
- `kind = vocabulary_quiz`, `completedAt` là thời điểm server ghi nhận lượt nộp (UTC có `Z`). `scorePercent` làm tròn xuống một chữ số thập phân và `passed` dùng ngưỡng 70% theo §9.1. `QuizResultDto` gồm `quizAttemptId: UUID`, `kind: QuizKind`, `totalQuestions: int`, `correctCount: int`, `scorePercent: number`, `passed: boolean`, `results: QuestionResultDto[]`, `streak: StreakDto` và `completedAt: datetime string`. Các trường cấp ngoài đều non-null. Quiz không cấp sao, mở khóa hay ghi Round/Topic progress.

Ví dụ request `POST /api/v1/vocabulary/quiz/submit` dùng bộ câu GET ở trên.

```json
{
  "topicId": "8b1dcca7-7d82-4a59-aa2c-000000000001",
  "answers": [
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000011",
      "answer": {
        "type": "multiple_choice",
        "optionId": "o1"
      }
    },
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000012",
      "answer": {
        "type": "picture_choice",
        "optionId": "o2"
      }
    },
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000013",
      "answer": {
        "type": "fill_blank",
        "text": "Hello"
      }
    },
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000014",
      "answer": {
        "type": "translate",
        "text": "Good morning"
      }
    },
    {
      "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000015",
      "answer": {
        "type": "fill_blank",
        "text": "later"
      }
    }
  ]
}
```

Ví dụ response HTTP `200`. Câu thứ hai chọn một option hợp lệ nhưng sai.

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "quizAttemptId": "8b1dcca7-7d82-4a59-aa2c-000000000020",
    "kind": "vocabulary_quiz",
    "totalQuestions": 5,
    "correctCount": 4,
    "scorePercent": 80.0,
    "passed": true,
    "results": [
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000011",
        "isCorrect": true,
        "correctAnswer": {
          "type": "multiple_choice",
          "optionId": "o1"
        },
        "explanation": null
      },
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000012",
        "isCorrect": false,
        "correctAnswer": {
          "type": "picture_choice",
          "optionId": "o1"
        },
        "explanation": null
      },
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000013",
        "isCorrect": true,
        "correctAnswer": {
          "type": "fill_blank",
          "text": "Hello"
        },
        "explanation": null
      },
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000014",
        "isCorrect": true,
        "correctAnswer": {
          "type": "translate",
          "tokenIds": [
            "t1",
            "t2"
          ]
        },
        "explanation": null
      },
      {
        "questionId": "8b1dcca7-7d82-4a59-aa2c-000000000015",
        "isCorrect": true,
        "correctAnswer": {
          "type": "fill_blank",
          "text": "later"
        },
        "explanation": null
      }
    ],
    "streak": {
      "current": 3,
      "lastLearningDate": "2026-10-04",
      "learnedToday": true
    },
    "completedAt": "2026-10-04T10:40:00Z"
  },
  "error": null
}
```

### 7.7. Flashcard & SRS

**`GET /flashcards`** 🔐 → `200`, `data` phân trang `FlashcardLibraryItemDto` (§6.12).

- Chỉ lấy Vocabulary có `user_vocabulary_progress.user_id` khớp user từ Bearer và `is_in_flashcard = true`. Kho và ôn tập dựa trên quyền sở hữu dòng progress. Bộ lọc Topic của kho không áp lại khóa Lesson/Topic lên từ đã lưu.
- `topicId` tùy chọn. UUID sai định dạng ⇒ `422 validation-error` (`INVALID_FORMAT`). Topic không tồn tại ⇒ `404 not-found`. Topic tồn tại mà user không có từ trong kho ⇒ danh sách rỗng. `search` tùy chọn, cùng quy tắc như §7.6. Kết hợp bộ lọc bằng AND. `page` và `limit` theo §2.5. `total` đếm sau lọc, trước phân trang.
- `addedAt = null` hoặc `nextReviewAt = null` nếu cột tương ứng là NULL trong dữ liệu cũ. Kho vẫn trả các mục này; GET không tự đặt ngày thay thế.
- Mỗi item có `intervalDays` (I1), `retrievability` và `memoryLevel` (§9.4.5). Hai field sau tính theo một mốc thời gian server cho cả trang. Lọc, tìm kiếm, sắp xếp và phân trang không đổi. Tính từ dòng progress đã đọc, không thêm truy vấn theo từng thẻ.

| `sort` | Thứ tự áp dụng trên toàn kết quả đã lọc |
|---|---|
| Vắng | `topics.order_index ASC`, `topics.id ASC`, `added_to_flashcard_at DESC NULLS LAST`, `vocabularies.id ASC` |
| `-addedAt` | `added_to_flashcard_at DESC NULLS LAST`, `vocabularies.id ASC` |
| `addedAt` | `added_to_flashcard_at ASC NULLS LAST`, `vocabularies.id ASC` |
| `word` | `lower(word) ASC`, `vocabularies.id ASC` |

`topics.order_index` chỉ duy nhất trong mỗi Level. Ở sort mặc định, đặt `topics.id` trước ngày thêm để các từ cùng Topic liền nhau kể cả khi nhiều Level dùng cùng `order_index`. Các sort tường minh sắp toàn bộ kết quả. Khi sort theo ngày, mục NULL luôn sau mục có ngày trong phạm vi đang sắp (trong Topic với mặc định, toàn danh sách với sort ngày tường minh). Sort `word` chỉ dùng từ và ID nên ngày NULL không ảnh hưởng. Ngoài whitelist ⇒ `422 validation-error` (`INVALID_ENUM`).

Ví dụ `GET /api/v1/flashcards?topicId=8b1dcca7-7d82-4a59-aa2c-000000000001&search=hello&page=1&limit=20` tại `2026-10-04T10:00:00Z`, cùng thẻ với ví dụ `GET /flashcards/review` bên dưới.

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "items": [
      {
        "id": "8b1dcca7-7d82-4a59-aa2c-000000000002",
        "topicId": "8b1dcca7-7d82-4a59-aa2c-000000000001",
        "word": "hello",
        "meaning": "xin chào",
        "partOfSpeech": "interjection",
        "phonetic": "/həˈloʊ/",
        "example": "Hello, how are you?",
        "imageUrl": null,
        "audioUrl": "https://owla.example/static/media/audio/hello.v1.mp3",
        "topicName": "Greetings",
        "addedAt": null,
        "status": "learning",
        "nextReviewAt": "2026-10-03T17:00:00Z",
        "intervalDays": 2,
        "retrievability": 0.8826,
        "memoryLevel": "fair"
      }
    ],
    "total": 1,
    "page": 1,
    "limit": 20,
    "totalPages": 1
  },
  "error": null
}
```

**`GET /flashcards/review`** 🔐 → `200`, `data` phân trang `FlashcardDto` (§6.8), query `page`, `limit` theo §2.5.


- Chỉ chọn progress của user hiện tại có `is_in_flashcard = true` và `next_review <= now`, tính theo một mốc thời gian server cho cả `items` và `total`. Bao gồm mốc bằng `now` và thẻ mới thêm qua C1 (§9.4). Dòng cũ có `next_review = NULL` vẫn xuất hiện trong kho, được loại khỏi hàng đợi do chưa có lịch đến hạn. GET không backfill lịch. `FlashcardDto.nextReviewAt` vẫn non-null.
- Sắp `next_review ASC` rồi `vocabularies.id ASC`. `total` là tổng thẻ đến hạn trước phân trang. Sprint 8 dùng `total` cho số thẻ đến hạn ở Practice. Home tính `reviewCount` thật theo cùng điều kiện ở Sprint 9 (§7.9).

- Mỗi item có `retrievability`, `memoryLevel`, `intervalPreview` (§6.8). `intervalPreview` gọi đúng hàm xếp lịch mà `POST` dùng, cùng mốc `now` với danh sách.
- Thẻ vừa `again` có `next_review` = 00:00 hôm nay nên **vẫn đến hạn** và vẫn được đếm trong `total` cho tới khi được đánh giá `hard`/`good`/`easy` (F4).

Ví dụ `GET /api/v1/flashcards/review?page=1&limit=1` tại `2026-10-04T10:00:00Z`, `SRS_ALGORITHM=fsrs`. Thẻ này có S = 1,5712 và D = 7,3801, đã qua 2 ngày lịch từ lần ôn gần nhất.

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "items": [
      {
        "vocabulary": {
          "id": "8b1dcca7-7d82-4a59-aa2c-000000000002",
          "topicId": "8b1dcca7-7d82-4a59-aa2c-000000000001",
          "word": "hello",
          "meaning": "xin chào",
          "partOfSpeech": "interjection",
          "phonetic": "/həˈloʊ/",
          "example": "Hello, how are you?",
          "imageUrl": null,
          "audioUrl": "https://owla.example/static/media/audio/hello.v1.mp3",
          "levelId": "8b1dcca7-7d82-4a59-aa2c-000000000003",
          "status": "learning",
          "isInFlashcard": true
        },
        "repetitionCount": 1,
        "intervalDays": 2,
        "easeFactor": 2.3,
        "lastReviewedAt": "2026-10-02T09:00:00Z",
        "nextReviewAt": "2026-10-03T17:00:00Z",
        "retrievability": 0.8826,
        "memoryLevel": "fair",
        "intervalPreview": { "again": 0, "hard": 4, "good": 5, "easy": 8 }
      }
    ],
    "total": 1,
    "page": 1,
    "limit": 1,
    "totalPages": 1
  },
  "error": null
}
```

**`POST /flashcards/review`** 🔐 → `200`, body `{vocabularyId, rating}`. `vocabularyId` là UUID, `rating` thuộc `SrsRating` (§6.1). UUID sai định dạng trả `422 validation-error` (`vocabularyId`, `INVALID_FORMAT`). Rating ngoài enum trả `422 validation-error` (`rating`, `INVALID_ENUM`).

- Từ không tồn tại hoặc user không có dòng `is_in_flashcard = true` cho từ ⇒ `404 not-found`. Dùng cùng lỗi nếu từ chỉ nằm trong kho người khác hoặc đã Undo.
- Cho phép chấm lặp theo §9.4. Endpoint nhận rating cho mọi thẻ đang trong kho của user, kể cả khi lịch ở tương lai hoặc lịch cũ là NULL. Mỗi lượt rating tính lại theo §9.4 từ trạng thái mới nhất và ghi SRS, `last_reviewed` và streak trong cùng transaction. Điều phối ghi đồng thời để hai lượt chấm không tính từ cùng một trạng thái cũ, kể cả khi một user chấm từ hai thiết bị.
- O16 (S9-BE-12): sau auth/quyền và khóa đọc trạng thái mới nhất, nếu `now < last_reviewed` khác NULL hoặc trạng thái SRS dự kiến không thể biểu diễn/lưu theo §9.4, trả `500 internal-error` an toàn và rollback cả SRS/streak. `now == last_reviewed` được phép. Không lộ timestamp/payload/raw DB error; không sửa lịch để né lỗi hoặc quy lỗi rating cho client.
- `FlashcardReviewResultDto` gồm `vocabularyId: UUID`, `status: VocabularyStatus`, `repetitionCount: int`, `intervalDays: int`, `easeFactor: number`, `nextReviewAt: datetime string (UTC có Z)` và `streak: StreakDto`. Các trường này đều non-null.
- Response còn có `memory: MemoryStateDto | null` và `memoryLevel: MemoryLevel | null`, là trạng thái **sau** lượt chấm; cả hai chỉ `null` khi `SRS_ALGORITHM=sm2`. `stability` và `difficulty` làm tròn 2 chữ số khi trả ra, database giữ đủ độ chính xác. Ngay sau khi chấm, `memory.retrievability` luôn là `1.0`, kể cả với `again`.
- Với `again` khi chạy `fsrs`: `intervalDays = 0`, `repetitionCount = 0`, `status = learning` (G4), `nextReviewAt` = 00:00 giờ Việt Nam **hôm nay** nên có thể nhỏ hơn thời điểm gọi API (F4); `memoryLevel = forgetting`. Khi chạy `sm2`: `intervalDays = 1` và lịch ngày mai.

Ví dụ request `POST /api/v1/flashcards/review`.

```json
{
  "vocabularyId": "8b1dcca7-7d82-4a59-aa2c-000000000002",
  "rating": "good"
}
```

Ví dụ response HTTP `200` sau khi chấm `good` cho thẻ ở trên, vào ngày 2026-10-04 theo giờ Việt Nam (`SRS_ALGORITHM=fsrs`).

```json
{
  "status": true,
  "message": "OK",
  "data": {
    "vocabularyId": "8b1dcca7-7d82-4a59-aa2c-000000000002",
    "status": "review",
    "repetitionCount": 2,
    "intervalDays": 5,
    "easeFactor": 2.3,
    "nextReviewAt": "2026-10-08T17:00:00Z",
    "streak": {
      "current": 3,
      "lastLearningDate": "2026-10-04",
      "learnedToday": true
    },
    "memory": { "stability": 4.93, "difficulty": 7.37, "retrievability": 1.0 },
    "memoryLevel": "strong"
  },
  "error": null
}
```

Cùng thẻ đó nếu chấm `again` thay vì `good` (chỉ phần `data`).

```json
{
  "vocabularyId": "8b1dcca7-7d82-4a59-aa2c-000000000002",
  "status": "learning",
  "repetitionCount": 0,
  "intervalDays": 0,
  "easeFactor": 2.1,
  "nextReviewAt": "2026-10-03T17:00:00Z",
  "streak": { "current": 3, "lastLearningDate": "2026-10-04", "learnedToday": true },
  "memory": { "stability": 0.45, "difficulty": 9.12, "retrievability": 1.0 },
  "memoryLevel": "forgetting"
}
```

Undo qua `vocabulary-action` C1 (§7.5) là thao tác gỡ trong MVP.

**`GET /flashcards/{vocabularyId}/memory`** 🔐 → `200`, `data` là `FlashcardMemoryDto`. Chỉ đọc, không ghi database, không tính streak.

- Từ không tồn tại, chưa thêm vào flashcard, đã gỡ khỏi flashcard (kể cả còn log cũ), hoặc chỉ thuộc user khác ⇒ `404 not-found` với cùng một thông báo, không phân biệt. UUID sai ⇒ `422 validation-error` (`vocabularyId`, `INVALID_FORMAT`).

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `vocabularyId` | UUID string | |
| `word`, `meaning` | string | |
| `targetRetention` | number | Mục tiêu nhớ đang dùng, `0.9` |
| `memory` | `MemoryStateDto` \| null | S, D sau lần ôn gần nhất và R hiện tại |
| `memoryLevel` | `MemoryLevel` \| null | §9.4.5 |
| `lastReviewedAt` | datetime string \| null | `last_reviewed` |
| `nextReviewAt` | datetime string \| null | `next_review`; `null` với dữ liệu cũ chưa có lịch |
| `elapsedDays` | int \| null | Số ngày lịch từ lần ôn gần nhất đến hôm nay (F2) |
| `intervalDays` | int \| null | Khoảng ôn đang lưu; `0` khi vừa `again` dưới `fsrs`; `null` khi chưa từng ôn |
| `curve` | `MemoryCurvePointDto[]` | `{ day: int, retrievability: number }` |
| `history` | `ReviewHistoryItemDto[]` | Tối đa 50 lượt, mới nhất trước |

- **`curve`:** `day` là số ngày kể từ lần ôn gần nhất, số nguyên tăng dần, bắt đầu từ 0. Điểm cuối `last = min(730, max(14, 2 × intervalDays, elapsedDays + 7))`. Đặt `n = min(60, last)`, các điểm là `day_i = floor(i × last / n + 0.5)` với `i = 0…n`. Tính bằng số nguyên: `(2 × i × last + n) // (2 × n)`. Cách này cho tối đa 61 điểm, không trùng, luôn có điểm đầu và điểm cuối. R làm tròn 4 chữ số. Khi `elapsedDays > 730`, hôm nay nằm ngoài đường cong.
- **`history[]`:** `reviewedAt` (datetime), `rating` (`SrsRating`), `elapsedDays` (int \| null), `predictedRetrievability` (number \| null, R **trước** lượt chấm đó, làm tròn 4 chữ số), `intervalDays` (int, khoảng ôn sau lượt đó). `elapsedDays` và `predictedRetrievability` là `null` ở lần ôn đầu; `predictedRetrievability` cũng `null` với lượt chấm bằng SM-2. Lấy từ `review_logs`, sắp `reviewed_at DESC, id DESC`. Chỉ lấy log có `reviewed_at` ≤ `lastReviewedAt` của thẻ vừa đọc, để một `POST` chen vào giữa không hiện lượt ôn mới cạnh trạng thái cũ; `lastReviewedAt = null` ⇒ `[]`. Thẻ chỉ có lịch sử SM-2 từ trước khi có log ⇒ `[]`.

| Trường hợp | `memory` | `memoryLevel` | `lastReviewedAt`, `elapsedDays`, `intervalDays` | `curve` | `history` |
|---|---|---|---|---|---|
| Đã ôn, `fsrs` | Có | Có | Có | Có | Theo log |
| Chưa từng ôn, `fsrs` | `null` | `not_reviewed` | `null` | `[]` | `[]` |
| Vừa `again`, `fsrs` | Có, R = 1,0 trong ngày | `forgetting` | Có, `intervalDays` = 0 | Có, 15 điểm trong tuần đầu | Theo log |
| Thẻ SM-2 chưa quy đổi, `fsrs` | Tính tạm theo §9.4.6, không ghi DB | Có | Có | Có | Theo log, có thể `[]` |
| `SRS_ALGORITHM=sm2` | `null` | `null` | Có nếu đã ôn, ngược lại `null` | `[]` | Theo log |
| Dữ liệu thẻ không nhất quán (H3) | `null` | `null` | Có nếu đã ôn, ngược lại `null` | `[]` | Theo log |

Ví dụ `GET /api/v1/flashcards/8b1dcca7-7d82-4a59-aa2c-000000000004/memory` ngày 2027-01-02 giờ Việt Nam (chỉ phần `data`). `curve` rút gọn còn 2 điểm đầu; response thật có 23 điểm, `day` từ 0 đến 22.

```json
{
  "vocabularyId": "8b1dcca7-7d82-4a59-aa2c-000000000004",
  "word": "apple",
  "meaning": "quả táo",
  "targetRetention": 0.9,
  "memory": { "stability": 10.96, "difficulty": 2.11, "retrievability": 0.9446 },
  "memoryLevel": "strong",
  "lastReviewedAt": "2026-12-28T13:00:00Z",
  "nextReviewAt": "2027-01-07T17:00:00Z",
  "elapsedDays": 5,
  "intervalDays": 11,
  "curve": [ { "day": 0, "retrievability": 1.0 }, { "day": 1, "retrievability": 0.9869 } ],
  "history": [
    { "reviewedAt": "2026-12-28T13:00:00Z", "rating": "good", "elapsedDays": 2, "predictedRetrievability": 0.9095, "intervalDays": 11 },
    { "reviewedAt": "2026-12-26T13:00:00Z", "rating": "good", "elapsedDays": null, "predictedRetrievability": null, "intervalDays": 2 }
  ]
}
```

Ví dụ từ đã thêm vào flashcard nhưng chưa ôn (chỉ phần `data`).

```json
{
  "vocabularyId": "8b1dcca7-7d82-4a59-aa2c-000000000004",
  "word": "apple",
  "meaning": "quả táo",
  "targetRetention": 0.9,
  "memory": null,
  "memoryLevel": "not_reviewed",
  "lastReviewedAt": null,
  "nextReviewAt": "2026-12-26T12:00:00Z",
  "elapsedDays": null,
  "intervalDays": null,
  "curve": [],
  "history": []
}
```

**`POST /flashcards/memory/simulate`** 🔐 → `200`, `data` là `MemorySimulationDto`. Phép tính độc lập cho màn Phòng thí nghiệm trí nhớ: **không đọc hoặc ghi tiến độ học của user**, không tính streak, không phụ thuộc `SRS_ALGORITHM`.

| Field request | Kiểu | Ràng buộc (sai ⇒ `422 validation-error`) |
|---|---|---|
| `targetRetention` | number, bắt buộc | `0.80 … 0.95`, tính cả hai đầu. Ngoài khoảng ⇒ `MIN_VALUE`/`MAX_VALUE`. Chuỗi hoặc boolean ⇒ `INVALID_FORMAT`. NaN, vô cực ⇒ `INVALID_VALUE` |
| `reviews` | array, bắt buộc | 1–20 phần tử, sai ⇒ `MIN_LENGTH`/`MAX_LENGTH` |
| `reviews[].day` | int, bắt buộc | `0 … 365`, sai ⇒ `MIN_VALUE`/`MAX_VALUE`. Không đổi kiểu hộ: `"2"`, `2.5`, `2.0`, `true` ⇒ `INVALID_FORMAT`. Phần tử đầu là `0`; các phần tử sau **không giảm**, được trùng ngày. Vi phạm hai điều kiện thứ tự ⇒ `field = reviews.{i}.day`, `code = INVALID_VALUE`, báo vi phạm đầu tiên |
| `reviews[].rating` | `SrsRating`, bắt buộc | Ngoài enum ⇒ `INVALID_ENUM` |

Field lạ ⇒ `422`, `INVALID_VALUE`, như `POST /flashcards/review`.

Ví dụ request.

```json
{
  "targetRetention": 0.9,
  "reviews": [
    { "day": 0, "rating": "good" },
    { "day": 2, "rating": "good" },
    { "day": 13, "rating": "again" },
    { "day": 13, "rating": "good" }
  ]
}
```

Ví dụ response tương ứng (chỉ phần `data`). `points` rút gọn còn điểm đầu và điểm cuối của mỗi segment.

```json
{
  "targetRetention": 0.9,
  "fsrs": {
    "reviews": [
      { "day": 0, "rating": "good", "predictedRetrievability": null, "stability": 2.31, "difficulty": 2.12, "intervalDays": 2, "nextReviewDay": 2 },
      { "day": 2, "rating": "good", "predictedRetrievability": 0.9095, "stability": 10.96, "difficulty": 2.11, "intervalDays": 11, "nextReviewDay": 13 },
      { "day": 13, "rating": "again", "predictedRetrievability": 0.8998, "stability": 1.54, "difficulty": 7.39, "intervalDays": 0, "nextReviewDay": 13 },
      { "day": 13, "rating": "good", "predictedRetrievability": 1.0, "stability": 1.57, "difficulty": 7.38, "intervalDays": 2, "nextReviewDay": 15 }
    ],
    "segments": [
      { "startDay": 0, "endDay": 2, "points": [ { "day": 0, "retrievability": 1.0 }, { "day": 2, "retrievability": 0.9095 } ] },
      { "startDay": 2, "endDay": 13, "points": [ { "day": 2, "retrievability": 1.0 }, { "day": 13, "retrievability": 0.8998 } ] },
      { "startDay": 13, "endDay": 27, "points": [ { "day": 13, "retrievability": 1.0 }, { "day": 27, "retrievability": 0.704 } ] }
    ]
  },
  "sm2": {
    "reviews": [
      { "day": 0, "rating": "good", "easeFactor": 2.5, "intervalDays": 1, "nextReviewDay": 1 },
      { "day": 2, "rating": "good", "easeFactor": 2.5, "intervalDays": 6, "nextReviewDay": 8 },
      { "day": 13, "rating": "again", "easeFactor": 2.3, "intervalDays": 1, "nextReviewDay": 14 },
      { "day": 13, "rating": "good", "easeFactor": 2.3, "intervalDays": 1, "nextReviewDay": 14 }
    ]
  }
}
```

- Mọi `day`, `startDay`, `endDay`, `nextReviewDay` tính từ lần ôn đầu tiên. `nextReviewDay = day + intervalDays`. Mỗi thuật toán bắt đầu từ thẻ mới và nhận đúng chuỗi `reviews` đã gửi. `targetRetention` chỉ ảnh hưởng `intervalDays`/`nextReviewDay` của FSRS; S, D và đường cong không đổi theo nó.
- `fsrs.reviews[]` và `sm2.reviews[]` có cùng số phần tử và thứ tự với request. `predictedRetrievability` chỉ `null` ở phần tử đầu. Làm tròn khi trả ra: R 4 chữ số, S và D 2 chữ số; phép tính lượt sau luôn dùng số chưa làm tròn.
- Mỗi `segment` là đường cong giữa hai lần ôn liên tiếp **khác ngày**, dùng trạng thái sau lần ôn cuối của `startDay`. Hai lần ôn cùng ngày không tạo segment ở giữa. Segment cuối kéo dài thêm `min(365, max(14, 2 × intervalDays))` ngày sau lần ôn cuối, với `intervalDays` của FSRS.
- Điểm trong segment: đặt `L = endDay − startDay`, `n = min(30, L)`, `day_i = startDay + floor(i × L / n + 0.5)` với `i = 0…n`. Tính bằng số nguyên: `startDay + (2 × i × L + n) // (2 × n)`. Tối đa 31 điểm, luôn có hai đầu. Điểm đầu có R = 1,0; điểm cuối bằng `predictedRetrievability` của lượt ôn đầu tiên vào `endDay`, trừ segment cuối.
- FSRS áp F4 và F7. SM-2 theo §9.4.8, `again` ⇒ 1 ngày. SM-2 **không có** đường cong vì thuật toán này không dự đoán xác suất nhớ.
- **SM-2 vượt phạm vi (I2):** SM-2 không có trần khoảng ôn. Khi ngày ôn kế tiếp vượt năm 9999, hoặc khoảng ôn vượt miền INTEGER, thì từ lượt đó tới hết chuỗi `easeFactor`, `intervalDays`, `nextReviewDay` của SM-2 cùng là `null`; `day` và `rating` vẫn có. Ngày SM-2 tính từ một mốc cố định trong code, không theo giờ hệ thống, nên cùng request luôn cho cùng response. Ví dụ 20 lượt `easy`: `null` từ lượt thứ 11.

Ví dụ hai phần tử liên tiếp của `sm2.reviews[]`, lượt thứ 10 và 11 khi gửi 20 lượt `easy` cùng ngày 0.

```json
[
  { "day": 0, "rating": "easy", "easeFactor": 4.0, "intervalDays": 703152, "nextReviewDay": 703152 },
  { "day": 0, "rating": "easy", "easeFactor": null, "intervalDays": null, "nextReviewDay": null }
]
```

**Ba kịch bản có sẵn của màn Phòng thí nghiệm trí nhớ** (`targetRetention = 0.9`). "Khoảng" là `intervalDays`, "Kế tiếp" là `nextReviewDay`.

| Kịch bản | `day` | `rating` | R trước | S | D | Khoảng FSRS | Kế tiếp FSRS | EF | Khoảng SM-2 | Kế tiếp SM-2 |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nhớ tốt | 0 | good | null | 2.31 | 2.12 | 2 | 2 | 2.5 | 1 | 1 |
| Nhớ tốt | 2 | good | 0.9095 | 10.96 | 2.11 | 11 | 13 | 2.5 | 6 | 8 |
| Nhớ tốt | 13 | good | 0.8998 | 46.28 | 2.1 | 46 | 59 | 2.5 | 15 | 28 |
| Nhớ tốt | 59 | good | 0.9004 | 162.86 | 2.1 | 163 | 222 | 2.5 | 38 | 97 |
| Hay quên | 0 | again | null | 0.21 | 6.41 | 0 | 0 | 2.3 | 1 | 1 |
| Hay quên | 0 | good | 1.0 | 0.25 | 6.4 | 1 | 1 | 2.3 | 1 | 1 |
| Hay quên | 1 | good | 0.7809 | 2.02 | 6.39 | 2 | 3 | 2.3 | 6 | 7 |
| Hay quên | 3 | again | 0.9007 | 0.53 | 8.8 | 0 | 3 | 2.1 | 1 | 4 |
| Hay quên | 3 | good | 1.0 | 0.58 | 8.79 | 1 | 4 | 2.1 | 1 | 4 |
| Hay quên | 5 | good | 0.7957 | 2.18 | 8.77 | 2 | 7 | 2.1 | 6 | 11 |
| Bỏ học 30 ngày | 0 | good | null | 2.31 | 2.12 | 2 | 2 | 2.5 | 1 | 1 |
| Bỏ học 30 ngày | 2 | good | 0.9095 | 10.96 | 2.11 | 11 | 13 | 2.5 | 6 | 8 |
| Bỏ học 30 ngày | 43 | good | 0.7886 | 88.9 | 2.1 | 89 | 132 | 2.5 | 15 | 58 |

Ở "Bỏ học 30 ngày", thẻ đến hạn ngày 13 theo FSRS nhưng ngày 43 mới ôn. FSRS thấy khả năng nhớ đã xuống 0,7886 mà vẫn nhớ được nên tăng S mạnh. SM-2 không xét số ngày trễ, nên cho cùng khoảng 15 ngày như khi ôn đúng hạn.

### 7.8. Grammar

**Quyền và dữ liệu chung.** Cả 4 endpoint dưới đây và nhánh check Grammar dùng trạng thái Level của user từ provider D22/§9.2; `unlocked` và `completed` đều được truy cập. Không suy quyền từ Level đang chọn hoặc từ Topic/Round. UUID sai định dạng ⇒ `422 validation-error`; bài/Level chỉ định không tồn tại ⇒ `404 not-found`; Level chỉ định hoặc Level chứa bài bị khóa ⇒ `403 level-locked`. Không truyền `userId` từ client. GET chỉ đọc, không ghi attempt/progress/streak.

**`GET /grammar`** 🔐 — Query: `levelId` (tùy chọn; mặc định = mọi Level đã mở), `page`, `limit` theo §2.5. `data` phân trang, item là `GrammarLessonSummaryDto`:
```json
{
  "items": [
    { "id": "uuid", "levelId": "uuid", "title": "Present Simple", "orderIndex": 1, "bestScorePercent": 80.0 }
  ],
  "total": 1, "page": 1, "limit": 20, "totalPages": 1
}
```
`bestScorePercent: number | null` = điểm cao nhất từ `quiz_attempts` của **user hiện tại**, `kind = grammar_quiz` và đúng `grammar_lesson_id`; chưa nộp bài ⇒ `null`. Không lấy kết quả Practice hoặc attempt của user khác. Quy tắc này dùng cho cả summary và detail. Không chỉ định `levelId` ⇒ lọc các Level đã mở trước phân trang; không có bài phù hợp ⇒ `items: []`, `total: 0`.

**`GET /grammar/{grammarLessonId}`** ➕ 🔐
```json
{
  "id": "uuid", "levelId": "uuid", "title": "Present Simple",
  "explanation": "Markdown…", "example": "Markdown…",
  "practiceQuestionCount": 5, "quizQuestionCount": 10, "bestScorePercent": null
}
```
`explanation` và `example` là **Markdown** (Android render bằng thư viện markdown; không HTML). Level chưa mở ⇒ `403 level-locked`.

**`GET /grammar/{grammarLessonId}/quiz?mode=`** ➕ 🔐 — `mode` ∈ `practice`, `quiz` (mặc định `quiz`). `data`:
```json
{ "grammarLessonId": "uuid", "mode": "quiz", "totalQuestions": 10, "questions": [ "QuestionDto…" ] }
```
Bộ câu theo **bài và purpose** là cố định khi seed: `source = grammar`, đúng `grammar_lesson_id`, `purpose = mode` (`practice` hoặc `quiz`). `totalQuestions` đếm số câu của bộ tương ứng và bằng `practiceQuestionCount` / `quizQuestionCount` trong detail (D21). GET chỉ xáo thứ tự câu/đáp án; không lấy mẫu ngẫu nhiên như Vocabulary Quiz, không đổi ID hay payload DB. Các số **5/10 trong ví dụ không phải số lượng bắt buộc**; số câu và phân bổ dạng câu chung còn mở (O14). Bộ rỗng theo các quyết định GET/submit riêng dưới đây.

**O14 — chốt riêng GET bộ rỗng (User, 2026-12-01, S9-BE-06):** sau khi xác thực và kiểm tra quyền bài/Level như trên, nếu bộ của `mode` không có câu, trả `200` với `grammarLessonId`, `mode`, `totalQuestions: 0`, `questions: []` trong envelope thông thường. Áp dụng cho cả `practice` và `quiz`, kể cả mặc định `quiz`. Quyết định này không chốt hành vi submit bộ Quiz rỗng, số câu bắt buộc hoặc O15.

| Loại câu Grammar | `AnswerDto` cho check/submit | `correctAnswer` khi trả feedback |
|---|---|---|
| `multiple_choice` | `{ type, optionId }` | Cùng `type`, `optionId` đúng |
| `sentence_correction` | `{ type, optionId }` | Cùng `type`, `optionId` đúng |
| `sentence_completion` | `{ type, optionId }` | Cùng `type`, `optionId` đúng |
| `fill_blank` | `{ type, text }` | Cùng `type`, phần tử đầu `acceptedAnswers` (§8.3) |

GET câu hỏi dùng `QuestionDto` public (§8.2), không chứa `correct*`, `accepted*`, `isCorrect` hoặc `explanation` ở mọi cấp. `explanation` của **bài học** ở GET detail là nội dung lý thuyết Markdown, khác giải thích đáp án của câu hỏi cần ẩn ở GET quiz.

**Practice** chỉ dùng `POST /questions/{id}/check`, không submit và không lưu kết quả. Check dùng được cho cả hai purpose, phải xác định bài/Level từ câu hỏi rồi kiểm quyền trước khi chấm; không lưu `QuizAttempt`/`QuizAnswer`, không tăng attempts hay cập nhật streak (§7.5). Sai `answer.type` hoặc option ngoài câu ⇒ `422 validation-error`. Câu Grammar sai phải có `explanation` có nội dung; câu đúng có thể trả `null` theo §6.10. §16.6 là snapshot lịch sử trước implement Sprint 9, không mô tả trạng thái runtime hiện tại.

**`POST /grammar/quiz/submit`** 🔐 → `200`
```json
{ "grammarLessonId": "uuid", "answers": [ { "questionId": "uuid", "answer": { "…": "…" } } ] }
```
Chỉ chấm bộ cố định `source = grammar`, đúng bài và `purpose = quiz`; không nộp bộ Practice. `answers` bắt buộc là array: thiếu field hoặc null ⇒ `422 validation-error`; **cho phép `answers: []`** với bộ Quiz không rỗng. Không dùng min 5/max 20 của Vocabulary Quiz cho Grammar. `questionId` không thuộc bộ Quiz của bài (kể cả câu Practice, bài/source khác, ID không tồn tại) hoặc trùng nhau ⇒ `422 validation-error`, field `answers.{index}.questionId`, code `INVALID_VALUE`. Sai type/option ngoài câu dùng `answers.{index}.answer.type`/`.optionId`, code `INVALID_VALUE`; option sai nhưng thuộc câu được chấm sai bình thường.

**O14/O15 — User chốt 2026-12-01, S9-BE-08:** sau auth và quyền Level, bộ Quiz rỗng ⇒ `500 internal-error` an toàn, không chia 0 hoặc lưu history/streak. GET bộ rỗng vẫn trả 200 như quyết định S9-BE-06. Với bộ Quiz không rỗng, mẫu số là toàn bộ bộ (`quizQuestionCount`, D21), câu thiếu tính sai; `answers: []` ⇒ 0/N, scorePercent=0.0, passed=false, results đủ N câu sai.

`data`: **QuizResultDto** (§7.6) với `kind = grammar_quiz`, `results: QuestionResultDto[]` bao gồm mọi câu trong bộ Quiz đúng một lần theo UUID tăng dần. Điểm floor một chữ số thập phân và `passed` dùng so sánh số nguyên theo §9.1. `correctAnswer` giữ đúng `type` của câu, kể cả câu thiếu. **`explanation` bắt buộc có nội dung trong mọi kết quả `isCorrect = false`**, kể cả câu thiếu; câu đúng cho phép null. Payload/type nội bộ hỏng hoặc thiếu explanation cần dùng ⇒ `500 internal-error` an toàn, rollback toàn bộ.

Mỗi submit hợp lệ (kể cả fail hoặc answers=[]) lưu **đúng một QuizAttempt** của user, kind=grammar_quiz, grammar_lesson_id đúng bài, topic_id=NULL, total_questions bằng mẫu số D21. Chỉ lưu **một QuizAnswer cho mỗi answer client đã gửi và được validate**, giữ JSON AnswerDto của user, không thay bằng correctAnswer. Không tạo row cho câu thiếu, không tạo AnswerDto giả và không đổi answer nullable. Fill blank text="" được gửi vẫn là câu đã trả lời, chấm sai và lưu QuizAnswer. Vì vậy QuizAnswer count có thể nhỏ hơn total_questions, kể cả 0 với answers=[].

Attempt, toàn bộ answer history và `streak_service.touch()` dùng cùng Session/transaction; completedAt lấy UTC từ server và cùng timestamp đó xác định ngày Asia/Ho_Chi_Minh cho streak. Submit hợp lệ đạt/fail/answers=[] đều touch streak; lỗi validation, quyền, nội dung hoặc persistence ⇒ rollback toàn bộ. Khóa hàng User như các submit hiện hành để serialize streak writers. Mỗi submit/retry hợp lệ tạo attempt mới, không deduplicate hoặc sửa attempt cũ. Chỉ trả thành công sau commit. Grammar Quiz không sinh sao và không mở khóa Round/Topic/Level; quyền Level không thay đổi bởi điểm Quiz. Các quyết định O14/O15 này chỉ áp dụng Grammar, không thay đổi Vocabulary Quiz.

### 7.9. Progress & Home

**`GET /progress`** 🔐
```json
{
  "totalStars": 22, "maxStars": 135,
  "levels": [
    {
      "levelId": "uuid", "name": "Beginner (A1)", "status": "unlocked",
      "stars": 22, "maxStars": 45, "progressPercent": 48.9,
      "topicsCompleted": 1, "topicsTotal": 3, "roundsCompleted": 8, "roundsTotal": 15,
      "topics": [
        { "topicId": "uuid", "name": "Greetings", "status": "completed",
          "stars": 14, "maxStars": 15, "roundsCompleted": 5, "roundsTotal": 5 }
      ]
    }
  ],
  "vocabulary": { "learned": 43, "inFlashcard": 40, "learning": 15, "review": 12, "mastered": 8, "skipped": 3, "dueToday": 12 },
  "grammar": { "lessonsTotal": 6, "lessonsAttempted": 2, "averageBestScorePercent": 75.0 },
  "recentQuizzes": [
    { "id": "uuid", "kind": "vocabulary_quiz", "title": "Greetings", "scorePercent": 80.0,
      "correctCount": 8, "totalQuestions": 10, "completedAt": "2026-10-04T10:40:00Z" }
  ]
}
```
Trong bộ nội dung MVP, `levels` đủ 3 Level, gồm cả Level khóa; ví dụ trên rút gọn mảng Level/Topic. Tổng và mẫu số lấy từ nội dung thực tế, không lấy số phần tử trong ví dụ làm yêu cầu seed.

**Phạm vi sao và phần trăm** (dùng chung `/levels`, `/topics`, `/progress`, `/home`, GET/PUT `/profile`):

- Sao là kỷ lục Round của user hiện tại, cộng mỗi Topic một lần; không cộng điểm Vocabulary/Grammar Quiz hay SRS. Dùng aggregate chung của Level Progress Provider/Topic (§9.2). Theo quy tắc tương thích Sprint 7, Topic có bất kỳ Round progress nào dùng tổng sao Round; chỉ khi hoàn toàn không có Round progress mới fallback sao `UserTopicProgress`. Không cộng đồng thời hai nguồn hoặc tự tạo progress bù.
- `totalStars` = tổng sao mọi Level của user, kể cả Level không được chọn; `maxStars` toàn hệ thống = tổng `maxStars` các Level. Level `stars` = tổng sao các Topic thuộc Level; Level `maxStars` = số Topic trong nội dung Level × 15. Với MVP: 15/Topic, 45/Level, 135 toàn hệ thống. Các giá trị 45/135 không thay cho việc kiểm tra nội dung DB.
- `ProgressLevelDto.progressPercent` và `LevelBriefDto.progressPercent` = `stars / maxStars × 100`, làm tròn một chữ số thập phân; `maxStars = 0` ⇒ `0.0`. **`TopicDto.progressPercent` vẫn theo số Round completed** ở §6.4, không đổi sang tỷ lệ sao. `ProgressTopicDto` không bổ sung field phần trăm. `topicsCompleted` theo Topic completed; `roundsCompleted` theo Round completed. Dữ liệu cũ thiếu Round progress có thể có sao fallback nhưng `roundsCompleted = 0`.

**VocabularyStatsDto** — mọi bộ đếm là số nguyên không âm, luôn có mặt; phạm vi là các từ của user hiện tại trong `user_vocabulary_progress`, không giới hạn bởi Level đang chọn:

| Field | Điều kiện đếm |
|---|---|
| `learned` (C6) | `status != new`, **bao gồm `skipped`**. Từ chưa có dòng progress được hiểu là `new`, không tính |
| `inFlashcard` | `is_in_flashcard = true`, gồm `in_flashcard`, `learning`, `review`, `mastered`; không tính `skipped`. Không chỉ đếm riêng status `in_flashcard` |
| `learning`, `review`, `mastered`, `skipped` | Mỗi field đếm status tương ứng; không suy từ số lần quiz hoặc số lần review |
| `dueToday` | Cùng điều kiện với `GET /flashcards/review.total`: `is_in_flashcard = true` và `next_review <= now`; gồm thẻ quá hạn, mới thêm đến hạn ngay và (F4, khi chạy `fsrs`) thẻ vừa `again` hôm nay, không chỉ thẻ có ngày lịch là hôm nay. NULL hoặc lịch tương lai không tính |

**GrammarStatsDto — O13, User chốt 2026-12-01 (S9-BE-09):**

| Field | Định nghĩa |
|---|---|
| `lessonsTotal` | COUNT toàn bộ GrammarLesson tồn tại trong hệ thống, gồm Level khóa/chưa chọn và bài chưa có Quiz/attempt; không hardcode 6 |
| `lessonsAttempted` | Số bài phân biệt có ≥1 QuizAttempt của user hiện tại, kind=grammar_quiz. Không lọc selected/unlocked Level; retry cùng bài chỉ tính một bài. Attempt điểm 0 hoặc nộp trắng thành công vẫn tính, không phụ thuộc QuizAnswer |
| `averageBestScorePercent` | MAX(score_percent) theo từng bài Grammar đã làm của user, rồi AVG các best score đó. Bài chưa làm không vào mẫu số; không lấy trung bình mọi attempt/tỷ lệ tổng correct_count/total_questions hoặc số QuizAnswer. Chưa có bài đã làm → null; có best score 0 vẫn tính, toàn 0 → 0.0 |

Trung bình tính/làm tròn bằng **Decimal half-up một chữ số thập phân**, không qua binary float trước bước làm tròn. Ví dụ bài A có attempt 20 và 80, bài B có attempt 0, bài C chưa làm ⇒ attempted=2, average=(80+0)/2=40.0. Đây là quy tắc cho chỉ số trung bình thống kê; `scorePercent` từng lượt submit vẫn **floor** theo §9.1. Nguồn Grammar stats là quiz_attempts được lọc user/kind/bài, không join quiz_answers làm mẫu số hoặc loại attempt nộp trắng. Các số 6/2/75.0 trong JSON chỉ minh họa.

`recentQuizzes` là tối đa **10 QuizAttempt** mới nhất của user hiện tại trên cả `vocabulary_quiz` và `grammar_quiz`, không phân trang và không gộp theo bài/best score; chưa có ⇒ `[]`. Lọc user/kind trước **ORDER BY completed_at DESC, id DESC LIMIT 10 tại SQL**; id là tie-breaker ổn định (S9-BE-10, 2026-12-01). Không loại attempt failed/điểm 0/nộp trắng, không lọc selected/unlocked Level hoặc Topic. Không join QuizAnswer để xác định attempt hoặc tính lại mẫu số/điểm.

Mỗi item là `QuizSummaryDto`: `id` = attempt.id, `kind` = attempt.kind, `title` = Topic.name cho Vocabulary hoặc GrammarLesson.title cho Grammar theo FK của attempt; `scorePercent`, `correctCount`, `totalQuestions`, `completedAt` lấy nguyên số liệu đã lưu. Một bài có nhiều attempt có thể xuất hiện nhiều lần, kể cả attempt Grammar không có QuizAnswer; totalQuestions vẫn là mẫu số D21 đã lưu. `completedAt` chuyển về UTC ISO-8601 có `Z`, không đổi sang giờ VN hoặc bỏ độ chính xác timestamp. Không trả results/answers/payload/feedback chi tiết hoặc dữ liệu cá nhân. Không dùng inner join làm mất history thiếu liên kết; lỗi nội dung server dùng cơ chế an toàn hiện có, không tự đặt title giả. Progress không có field streak riêng; không tự thêm field để hiện thực §9.3.

**`GET /home`** 🔐 — Home chỉ cần **1 request**:
```json
{
  "username": "nhat_dao",
  "level": { "id": "uuid", "name": "Beginner (A1)", "stars": 7, "maxStars": 45, "progressPercent": 15.6 },
  "streak": { "current": 3, "lastLearningDate": "2026-10-04", "learnedToday": true },
  "totalStars": 7, "maxStars": 135,
  "currentTopic": {
    "id": "uuid", "name": "Greetings", "lessonId": "uuid",
    "round": { "id": "uuid", "roundNumber": 3, "type": "matching" },
    "isNew": false
  },
  "reviewCount": 12,
  "flashcardCount": 40
}
```
- `level = null` và `currentTopic = null` nếu chưa chọn Level. Với Level đang chọn, không có Topic `unlocked` chưa completed ⇒ `currentTopic = null`. Các field nullable vẫn xuất hiện; không bỏ key.
- `currentTopic.round` = Round **đầu tiên chưa completed** theo số Round tăng dần của Topic `unlocked` đầu tiên chưa completed trong Level hiện tại. Sprint 5 dùng Activity thật thay placeholder; chưa có Activity phù hợp ⇒ `round = null` (`HomeRoundDto` hoặc `null`), không dựng ID giả. Dựa trên progress đã lưu sau submit. Home tái sử dụng snapshot provider trong request, không gọi lại theo từng Topic.
- `currentTopic.isNew` (C5) là boolean, false khi user có Round của Topic với `attempts > 0` **hoặc** `status = completed` (tương thích dữ liệu cũ); nếu chưa có, true. Chỉ một dòng mở khóa `attempts = 0` chưa completed không làm Topic thành đã học. Không suy từ Vocabulary progress hoặc D22, vốn chỉ cần tồn tại dòng.
- `reviewCount = vocabulary.dueToday = GET /flashcards/review.total` khi so cùng user và cùng mốc `now`, dùng `total` trước phân trang thay vì `items.length`. `flashcardCount = vocabulary.inFlashcard` (toàn kho, không áp filter Topic/Level/search), không đồng nghĩa với `learned` dù hai số có thể trùng khi không có từ skipped. Thẻ có `next_review = NULL` vẫn tính trong kho nhưng không tính đến hạn. Các giá trị giữa request khác nhau có thể đổi khi qua mốc đến hạn hoặc có lượt ghi xen giữa.
- `streak` dùng §9.3, `lastLearningDate` có thể null; chưa học ⇒ `{ current: 0, lastLearningDate: null, learnedToday: false }`. Đọc không ghi đè DB. Các thống kê trên vẫn theo user toàn hệ thống khi `level = null`; không ép về 0 chỉ vì chưa chọn Level. S9-BE-11 dùng một snapshot D22 cho Level và tổng sao, một cutoff aware cho aggregate Vocabulary và helper đọc streak dùng chung với Profile. Home không cần tải ProgressDto, Grammar aggregate hoặc recentQuizzes. Cùng cutoff không bảo đảm các HTTP request riêng biệt có cùng DB snapshot khi có concurrent write; §16.6 là snapshot lịch sử trước Sprint 9.
- Home hiển thị sao **Level** (`level.stars/level.maxStars` = X/45); `totalStars/maxStars` (X/135) là toàn hệ thống.

### 7.10. Notifications

**`GET /notifications/settings`** / **`PUT /notifications/settings`** 🔐
```json
{ "dailyReminderEnabled": true, "reminderTime": "20:00", "reviewReminderEnabled": true }
```
Chưa từng lưu ⇒ GET trả mặc định `true / "20:00" / true`. `PUT` thay thế toàn bộ (3 field **bắt buộc**), trả lại object đã lưu. Kiểu dữ liệu theo §2.3: boolean JSON `true/false` (không string hoặc số); `reminderTime` là chuỗi `HH:mm` 24h theo `Asia/Ho_Chi_Minh`; lỗi input theo §3.

**`POST /notifications/device-token`** 🔐 → `200`, `data: null` — *upsert*, **idempotent**
```json
{ "fcmToken": "fcm_abc…", "platform": "android" }
```
Gọi khi: đăng nhập thành công và mỗi lần FCM `onNewToken`. `fcmToken` duy nhất toàn hệ thống: nếu token đang thuộc user khác ⇒ chuyển sang user hiện tại. `platform` ∈ {`android`} (MVP). Một user có nhiều token (nhiều thiết bị).

**Hợp đồng FCM data payload** (Backend gửi, Android xử lý; chỉ dùng khối `data`):

| `type` | Khi nào | `deepLink` |
|---|---|---|
| `daily_reminder` | Đến giờ nhắc & hôm nay chưa học | `englishlearning://home` |
| `review_due` | Có thẻ đến hạn ôn | `englishlearning://review` |

```json
{ "type": "review_due", "deepLink": "englishlearning://review", "title": "Đến giờ ôn từ!", "body": "Bạn có 12 từ cần ôn hôm nay." }
```
Mọi giá trị là **string**. Android bỏ qua `type` lạ. Theo phê duyệt nhánh B S10-BE-08, daily và review dùng chung giờ nhắc, mỗi switch điều khiển riêng type tương ứng. Từ giờ đã chọn đến trước nửa đêm Việt Nam, daily xét chưa học, review xét due kể cả khi đã học. Khi cả hai thỏa, lập hai event. Mỗi user/type/ngày có một event, mỗi registration có receipt riêng. Token mới trong ngày được xét theo điều kiện hiện tại. Refresh cùng owner giữ registration, chuyển owner hoặc logout rồi đăng ký lại tạo binding mới. Trước gửi kiểm lại owner, settings và nội dung. Không bù ngày cũ hay gửi lại receipt accepted khi đổi settings. FAILED xác định còn retry được xử lý theo budget/cửa sổ tại kế hoạch §16. UNKNOWN giữ riêng và không auto resend. Quyết định và giới hạn giao nhận ở [kế hoạch §15–16](docs/backend/sprint-10-backend-plan.md#15-s10-be-08b). Nội dung Sprint 10 đã chốt theo ủy quyền User ở S10-BE-13; Git PR/review/merge chưa được tuyên bố (§12).

---

## 8. Question & Answer schema

### 8.1. Nguyên tắc

Một schema cho **mọi** nguồn câu hỏi (Round, Vocabulary Quiz, Grammar). `QuestionDto` là **discriminated union theo `type`**, `AnswerDto` cũng theo `type`. `type` của answer **phải khớp** type câu hỏi.

### 8.2. `QuestionDto`

Trường chung:
```json
{ "id": "uuid", "order": 1, "type": "multiple_choice",
  "prompt": "Chọn nghĩa đúng của \"hello\"", "imageUrl": "https://… | null", "audioUrl": "https://… | null" }
```

Field riêng theo `type` (các field không áp dụng **không xuất hiện** — Android dùng `@JsonClassDiscriminator("type")`):

| `type` | Field riêng | Ghi chú |
|---|---|---|
| `learn_card` | `vocabulary: VocabularyDto` | Round 1 |
| `multiple_choice` | `options: [{ id, text }]` | |
| `picture_choice` | `options: [{ id, imageUrl }]` | |
| `matching` | `left: [{ id, text \| null, imageUrl \| null }]`, `right: [{ id, text \| null, imageUrl \| null }]` | `right` đã xáo |
| `fill_blank` | `sentence` (chứa `___`), `wordBank: string[] \| null` | `wordBank = null` ⇒ gõ tự do |
| `translate` | `sourceText`, `direction` ∈ {`en_to_vi`, `vi_to_en`}, `tokens: [{ id, text }]` | dùng token hoặc gõ text (D13) |
| `sentence_order` | `tokens: [{ id, text }]` | sắp token thành câu đúng |
| `sentence_correction` | `options: [{ id, text }]` | `prompt` là câu sai; chọn câu đã sửa đúng |
| `sentence_completion` | `sentence` (chứa `___`), `options: [{ id, text }]` | chọn từ/cụm điền vào |

> `multiple_choice`, `picture_choice`, `sentence_correction`, `sentence_completion` đều trả lời bằng `optionId`. Android có thể dùng chung 1 composable cho 3 loại dạng chữ (`multiple_choice`, `sentence_correction`, `sentence_completion`); `picture_choice` hiển thị ảnh nên UI riêng. `fill_blank` trả lời bằng `text`, `translate` bằng `tokenIds` hoặc `text`, `sentence_order` bằng `tokenIds`. Matching dùng một cặp ở `check` và dùng `pairs` cùng `attempts` tùy chọn ở `submit`.

Round 4 content convention: for `fill_blank` and `sentence_order`, `prompt` may contain the authored Vietnamese meaning of the sentence; `sentence`/`tokens` remain the English exercise. Older generic instruction prompts may be omitted from the meaning area by Android. `translate` continues to display `sourceText` once. Optional `imageUrl` illustrates any of these types using D24; it may directly cue an answer. No answer fields are exposed and grading is unchanged.

Quy ước nội dung Vocabulary Quiz (từ v1.7.5): `prompt` chỉ chứa nội dung, không lặp lại yêu cầu vì tiêu đề trên client đã nêu yêu cầu theo `type`. `multiple_choice` và `picture_choice` trả đúng từ tiếng Anh cần hỏi. `fill_blank` trả bản dịch tiếng Việt của cả câu đúng, hiện ngay từ đầu và không đổi theo lựa chọn. Câu chưa có bản dịch giữ prompt chung `Complete the sentence.`; client không coi giá trị này là bản dịch và ẩn dòng đó. `translate` giữ nguyên, client chỉ hiển thị `sourceText`. Kiểu dữ liệu của `prompt` không đổi, vẫn bắt buộc và khác rỗng.

### 8.3. `AnswerDto` (request của `check` / `submit`) và `correctAnswer` (response)

| `type` | Field | Ghi chú |
|---|---|---|
| `multiple_choice`, `picture_choice`, `sentence_correction`, `sentence_completion` | `optionId` | |
| `matching` | Check: `leftId`, `rightId`. Submit: `pairs: [{ leftId, rightId }]`, `attempts?: [{ leftId, rightId }]` | Xem C2 bên dưới |
| `fill_blank` | `text: string` (≤ 100 ký tự) | So khớp với `acceptedAnswers` sau chuẩn hóa |
| `translate` | Đúng một trong `tokenIds: string[]` hoặc `text: string` | Chuỗi token so với `acceptedSequences`, text so với `acceptedAnswers` sau chuẩn hóa |
| `sentence_order` | `tokenIds: string[]` | So khớp với `acceptedSequences` |

Option ID, `leftId`, `rightId` và token ID là chuỗi cục bộ của câu hỏi, như `l1`, `r1`, `t1`. `questionId` và `roundId` là UUID. `answer.type` khác `question.type` ⇒ `422 validation-error`.

**Matching (C2)**

- `check` yêu cầu đúng một cặp qua `answer.leftId` và `answer.rightId`. Cả hai ID phải thuộc cột tương ứng của câu hỏi. Cặp đúng/sai hợp lệ trả `200` với `isCorrect` cho cặp đó (6.10). ID ngoài cột tương ứng hoặc sai shape ⇒ `422 validation-error`.
- `submit` yêu cầu `pairs` là các cặp cuối, có đúng một cặp cho mỗi `leftId`. Thiếu `leftId`, lặp `leftId`, lặp `rightId`, hoặc có ID ngoài cột tương ứng của câu trong `pairs` hay `attempts` ⇒ `422 validation-error`. Trường hợp bỏ qua cả câu áp dụng 7.5.
- `attempts` là lịch sử theo thứ tự client gửi. Một `leftId` được phép xuất hiện nhiều lần với cùng hoặc khác `rightId`. Cặp cuối trong `attempts` có thể khác cặp trong `pairs`. Vắng `attempts` hoặc gửi `attempts: []` đều dùng `pairs` cho mọi `leftId`.
- Backend lấy cặp đầu tiên trong `attempts` của từng `leftId`. Nếu `leftId` đó chưa có trong `attempts`, lấy cặp trong `pairs`. So cặp được chọn với `correctPairs` để tính đúng/sai của **một đơn vị**. Mọi lần thử sau của cùng `leftId` không ảnh hưởng điểm. Kết quả check hoặc điểm do client tính không được dùng để chấm.

**Fill blank, Translate và Sentence order**

- Chuẩn hóa cả text gửi lên và từng đáp án khi so khớp: trim khoảng trắng đầu/cuối, Unicode casefold, gộp mỗi dãy ký tự khoảng trắng thành một dấu cách. Giữ dấu câu, dấu tiếng Việt và các ký tự khác ngoài những thay đổi do chuẩn hóa này. Áp dụng cho `fill_blank` và nhánh `text` của `translate`.
- Translate yêu cầu đúng một trong hai field `tokenIds` hoặc `text`. Gửi cả hai, thiếu cả hai, hoặc gửi `null` thay cho giá trị của field ⇒ `422 validation-error`.
- Với Translate và Sentence order, mọi token ID phải thuộc câu và không lặp trong `tokenIds`. Vi phạm ⇒ `422 validation-error`. Chuỗi hợp lệ được so khớp đúng thứ tự với từng `acceptedSequences`. Dãy token ngắn hơn chỉ đúng nếu trùng một chuỗi có trong `acceptedSequences`. Với Sentence order, chọn thiếu token hợp lệ tính sai với `200`.
- Với dạng chấm theo câu, `correctAnswer` là một `AnswerDto` của cùng `type`. Fill blank trả `text` là phần tử đầu tiên của `acceptedAnswers`. Translate và Sentence order trả `tokenIds` là phần tử đầu tiên của `acceptedSequences`. Translate giữ cùng shape feedback theo token cho cả hai phương thức nhập. Matching áp dụng quy định riêng ở 6.10.

---

## 9. Business rules do Backend sở hữu

Android **không** tự tính các thứ dưới đây — chỉ hiển thị giá trị Backend trả về (single source of truth, plan §12). Ngoại lệ duy nhất là sao tạm trong lượt đang làm, xem cuối §9.1.

### 9.1. Điểm & sao

- Với Round chấm điểm, `totalQuestions` là tổng đơn vị của bộ câu cố định (D21), kể cả mục bỏ qua. Một câu Matching có một đơn vị cho mỗi `leftId`. Mỗi câu thuộc dạng chấm khác có một đơn vị. `correctCount` là tổng số đơn vị đúng. Ví dụ seed Round 3 dự kiến hai câu × năm cặp, trả `questions.length = 2` và `totalQuestions = 10`.
- Round 1 giữ cách đếm theo thẻ. Submit hợp lệ đặt `correctCount = totalQuestions` (số thẻ), điểm 100% và `results: []` theo 7.5.

```
scorePercent = floor(correctCount / totalQuestions × 100, 1 chữ số thập phân)   (69.96 → 69.9)
So sánh MỌI ngưỡng bằng SỐ NGUYÊN: correctCount × 100 >= totalQuestions × T   (T = 70, 80, 100; không dùng float)
```

| Điểm | passed | stars |
|---|---|---:|
| < 70% | false | 0 |
| 70% – < 80% | true | 1 |
| 80% – < 100% | true | 2 |
| 100% | true | 3 |

- Vocabulary Quiz dùng `totalQuestions = answers.length` theo D21, mỗi câu một đơn vị. Dùng cùng `scorePercent` và phép so số nguyên ở ngưỡng 70% cho `passed`. Bảng sao và quy tắc mở khóa áp dụng cho Round.
- Grammar Quiz dùng `totalQuestions = quizQuestionCount` của bộ cố định theo bài/purpose (D21, §7.8), mỗi câu một đơn vị; thiếu câu tính sai. Dùng cùng cách tính `scorePercent` và so số nguyên ở ngưỡng 70% cho `passed`, không sinh sao/unlock.
- `stars` của Round trong progress = **max** các lần nộp. Làm lại **không giảm** sao.
- Topic `stars` = tổng sao tốt nhất 5 Round; Level = tổng 3 Topic; `totalStars` tối đa 135.
- Round 1 (`learn`): có ít nhất 1 thẻ, không còn từ `new` ⇒ 100% ⇒ 3⭐. Không có progress ⇒ `new`; “đã học” = `status != new`. Ghi sao, unlock và streak theo 7.5.1.
- **Sao tạm trên thanh tiến trình (từ v1.7.5):** trong lúc làm Round, Android được quy đổi kết quả mà server đã chấm thành số sao để hiển thị, dùng đúng bảng và phép so số nguyên ở trên. Tử số là số đơn vị được `POST /questions/{id}/check` trả `isCorrect = true` ở lần trả lời đầu tiên, mẫu số là `totalQuestions` của Round. Round 1 dùng số thẻ đã xử lý trên tổng số thẻ. Câu chưa có kết quả từ server không được tính. Lượt sửa lỗi không cộng thêm sao. Android không tự chấm đáp án, không gửi sao tạm lên server và không dùng nó để mở khóa. `stars` trong kết quả submit luôn là kết quả cuối cùng.

### 9.2. Unlock & trạng thái
```
Round N đạt ≥ 70% → mở Round N+1
Round 5 đạt ≥ 70% → Topic completed → mở Topic kế (cùng Level)
Topic 3 completed → Level completed → mở Level kế
```
- Chỉ tính ở `rounds/{id}/submit`. Trạng thái Level **suy ra** từ `user_topic_progress` (không có bảng riêng).
- **Level `unlocked`** nếu thỏa **một** trong: (a) Level 1; (b) Level liền trước `completed`; (c) là `selectedLevelId` của user; (d) user **đã có tiến độ** trong Level đó, tức có ≥ 1 dòng `user_round_progress` hoặc `user_vocabulary_progress` thuộc Level (D22 — đổi Level không khóa lại Level đã học). **`completed`** khi cả 3 Topic `completed`. Chưa chọn Level (`null`) ⇒ cả 3 `unlocked` để chọn (D14).
- Hệ quả cần biết: user chưa có tiến độ chọn Level 3 lần đầu ⇒ Level 2 chuyển từ `unlocked` sang `locked` (nếu Level 1 chưa `completed`). Đây là chủ đích; Android chỉ render theo `status` do Backend trả.
- **Topic `unlocked`**: Level mở **và** (là Topic đầu, hoặc Topic trước `completed`). Level `locked` ⇒ mọi Topic `locked`.
- **Round `unlocked`**: Topic mở **và** (Round 1, hoặc Round trước `completed`). `completed` = đã đạt ≥ 70% ít nhất một lần.

**Tích hợp D22 từ Sprint 5:** chỉ `services/level_progress_provider.py` hợp nhất nguồn Topic/Round/Vocabulary, lọc user hiện tại và truy vấn theo lô (không N+1). Round suy Level qua Activity → Lesson → Topic; Vocabulary qua Vocabulary/Topic. Giữ fallback `UserTopicProgress` của Sprint 4 trong giai đoạn chuyển tiếp; không sao chép quy tắc sang Level/Topic/Profile service. Kiểm tra lại sau khi Sprint 7 ghi Round progress trước khi bỏ fallback.

### 9.3. Streak
- "Ngày học" (múi giờ `Asia/Ho_Chi_Minh`) = có ≥ 1 trong: nộp Round, nộp Vocabulary Quiz, nộp Grammar Quiz, chấm flashcard.
- Cập nhật khi xảy ra hoạt động: `lastLearningDate` = hôm qua ⇒ `current + 1`; = hôm nay ⇒ giữ; còn lại ⇒ reset về `1`.
- Khi **đọc** (`/auth/me`, `/profile`, `/home`, `/progress`): nếu `lastLearningDate` cách hôm nay ≥ 2 ngày ⇒ trả `current = 0` (chưa ghi đè DB đến lần học kế).
- `learnedToday = (lastLearningDate == hôm nay)`.

### 9.4. SRS (FSRS-6, giữ SM-2 để quay lui)

> **Trạng thái:** đã triển khai ở FSRS-BE-04 cho `POST /flashcards/review` và ở FSRS-BE-05 cho phần đọc (§9.4.5, `intervalPreview`, G3 cho `GET`). Công thức FSRS nằm ở `backend/app/services/fsrs_core.py`, SM-2 ở `spaced_repetition_service.py`; `review_scheduler.py` chọn thuật toán và lập kết quả cho thẻ và log; `flashcard_memory.py` tính các giá trị chỉ đọc cho cả bốn endpoint; `memory_simulation_service.py` mô phỏng một chuỗi đánh giá mà không đụng dữ liệu học (FSRS-BE-06).

#### 9.4.1. Quy tắc chung cho cả hai thuật toán

- Khi thêm mới qua C1, đặt `repetitionCount = 0`, `intervalDays = 0`, `easeFactor = 2.5`, `status = in_flashcard`, `lastReviewedAt = null` và `nextReviewAt = now` (đến hạn ngay); `stability` và `difficulty` là NULL. Thêm lặp giữ lịch sử theo §7.5.
- Thẻ "đã ôn" ⇔ `last_reviewed IS NOT NULL`.
- Ghi `last_reviewed = now` (UTC) cho mọi rating, kể cả `again`. Tính `nextReviewAt` tại 00:00 `Asia/Ho_Chi_Minh` của ngày địa phương hiện tại cộng `intervalDays` mới, rồi chuyển sang UTC có `Z`. Ví dụ chấm ngày 2026-10-04 được khoảng 6 ngày: mốc `2026-10-10T00:00:00+07:00` trả về `2026-10-09T17:00:00Z`. Điều kiện đến hạn là `nextReviewAt <= now` (§7.7).
- Giữ `isInFlashcard = true` sau mọi rating.
- Mỗi rating hợp lệ trong cùng ngày đều cập nhật SRS từ trạng thái sau lần ghi trước, và là một lượt ôn riêng. `streak_service.touch()` chỉ ghi nhận một ngày học theo §9.3.
- **O16 — quyết định User, 2026-12-01, S9-BE-12:** không gộp lượt review theo ngày, không cooldown/idempotency, không dùng next_review cũ làm mốc. Mỗi request hợp lệ dùng một instant aware lấy sau khi chờ khóa; next_review vẫn từ ngày review hiện tại theo công thức trên. Quyền review thẻ trong kho ở lịch tương lai/NULL tại §7.7 giữ nguyên.
- Khi `last_reviewed IS NULL`, thẻ chưa có lịch sử là hợp lệ. Nếu khác NULL, so `now` và `last_reviewed` theo cùng trục UTC: bằng nhau được phép; nhỏ hơn là clock lùi phía server, trả `500 internal-error` an toàn và rollback. Không thay now bằng last_reviewed, sửa timestamp tương lai hoặc thay chính sách đọc streak của toàn hệ thống.
- User và progress được khóa theo thứ tự hiện hành User → thẻ, đọc/refresh trạng thái mới nhất sau chờ khóa, không lost update kể cả cùng timestamp. SRS, `review_logs` và streak commit cùng một transaction; lỗi preflight/touch/flush/commit rollback toàn bộ, không báo thành công trước commit. Không tự retry transaction hoặc áp dụng lại rating.
- Riêng các `GET`: nếu `now < last_reviewed`, dùng `elapsedDays = 0` để hiển thị và không ghi gì, để một thẻ có thời gian bất thường không làm hỏng cả danh sách: R = 1,0 và vẫn có `intervalPreview`. `POST` vẫn trả `500` như trên.
- Các `GET` gặp thẻ có dữ liệu không nhất quán hoặc không tính được lịch: thẻ vẫn nằm trong danh sách và vẫn được đếm trong `total`, các field FSRS của riêng thẻ đó là `null` (H3), server ghi một cảnh báo không kèm thông tin cá nhân. Lỗi lập trình vẫn là `500`.

#### 9.4.2. Đầu vào và hằng số FSRS-6

- `t` = số ngày lịch Việt Nam giữa `last_reviewed` và `now` (F2). `g` = rating: `again` 1, `hard` 2, `good` 3, `easy` 4. `r` = mục tiêu nhớ, `0.9`.
- 21 tham số `w[0]…w[20]`, phiên bản `fsrs6-default`:

```text
0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001,
1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629, 1.6483, 0.6014,
1.8729, 0.5425, 0.0912, 0.0658, 0.1542
```

- S luôn trong `[0.001, 36500]`, D trong `[1, 10]`. Tính bằng số thực double, không làm tròn trước khi lưu.

#### 9.4.3. Công thức FSRS-6

```text
decay  = -w[20]
factor = 0.9 ** (1 / decay) - 1

R(t, S) = (1 + factor * t / S) ** decay
I(r, S) = round(S / factor * (r ** (1 / decay) - 1)), giới hạn trong [1, 365]

Lần ôn đầu (last_reviewed IS NULL):
  S     = w[g - 1]
  D0(g) = w[4] - exp(w[5] * (g - 1)) + 1
  D     = clamp(D0(g), 1, 10)

Ôn cùng ngày (t = 0):
  inc = exp(w[17] * (g - 3 + w[18])) * S ** (-w[19])
  nếu g >= 2: inc = max(inc, 1)
  S'  = S * inc

Ôn khác ngày (t >= 1), R = R(t, S):
  g = 1:
    long  = w[11] * D ** (-w[12]) * ((S + 1) ** w[13] - 1) * exp((1 - R) * w[14])
    short = S / exp(w[17] * w[18])
    S'    = min(long, short)
  g >= 2:
    hard = w[15] nếu g = 2, ngược lại 1
    easy = w[16] nếu g = 4, ngược lại 1
    S'   = S * (1 + exp(w[8]) * (11 - D) * S ** (-w[9])
                * (exp((1 - R) * w[10]) - 1) * hard * easy)

D sau mọi lần ôn không phải lần đầu (kể cả cùng ngày):
  delta  = -w[6] * (g - 3)
  damped = D + (10 - D) * delta / 9
  D'     = clamp(w[7] * D0(4) + (1 - w[7]) * damped, 1, 10)

S' = clamp(S', 0.001, 36500)
```

- S' tính bằng **D cũ**. `D0(4)` trong bước tính D' là giá trị **chưa** clamp.
- `round` là `round()` của Python, làm tròn nửa về số chẵn, để khớp `py-fsrs`. Quy tắc `ROUND_HALF_UP` chỉ thuộc SM-2 (§9.4.8).

#### 9.4.4. Lịch và trạng thái sau khi đánh giá bằng FSRS

| Rating | `intervalDays` mới | `repetitionCount` mới | `easeFactor` mới |
|---|---|---|---|
| `again` | **0** (F4) | 0 | `max(1.3, ef − 0.2)` |
| `hard` | `I(0.9, S')` | giữ nguyên | `max(1.3, ef − 0.15)` |
| `good` | `I(0.9, S')` | `+ 1` | `ef` |
| `easy` | `I(0.9, S')` | `+ 1` | `ef + 0.15` |

- FSRS không dùng `easeFactor`; cột này chỉ được cập nhật theo đúng quy tắc SM-2 để quay lui được (F9, G1). Không tính khoảng ôn SM-2 khi chạy `fsrs`, nên `interval` lớn không gây lỗi tràn số của SM-2.
- `status` dựa trên giá trị **mới**, xét theo thứ tự (F5, G4):
  1. Đánh giá là `again` ⇒ `learning`, bất kể S'.
  2. S' ≥ 21 (S chưa làm tròn) ⇒ `mastered`.
  3. `repetitionCount ≥ 2` ⇒ `review`.
  4. Còn lại ⇒ `learning`.
- `status` độc lập với `memoryLevel`: `status` là giai đoạn học, `memoryLevel` là khả năng nhớ lúc này.
- `intervalPreview` = `intervalDays` của bảng trên cho từng rating, tính bằng cùng hàm. Dưới FSRS `again` luôn là `0`; từ chưa từng ôn là `0 / 1 / 2 / 8`.
- Preflight: S', D' hữu hạn và trong miền §9.4.2, `repetition_count`/`interval` trong miền INTEGER, EF lưu được như §9.4.8. Trạng thái không hợp lệ ⇒ `500 internal-error`, rollback, không ghi gì (O16). Thẻ có `last_reviewed` là NULL mà S hoặc D khác NULL là dữ liệu không nhất quán, cũng trả `500`, không tự đoán.

#### 9.4.5. `retrievability` và `memoryLevel` khi đọc

- `retrievability = R(t, S)` với `t` là số ngày lịch từ `last_reviewed` đến hôm nay, làm tròn 4 chữ số khi trả ra. Trong cùng ngày ôn, giá trị là `1.0`.

| Thứ tự xét | Điều kiện | `memoryLevel` |
|---|---|---|
| 1 | Chưa từng ôn | `not_reviewed` |
| 2 | Vừa bấm Quên, chưa đánh giá lại (H2), kể cả khi R = 1,0 | `forgetting` |
| 3 | R ≥ 0,90 | `strong` |
| 4 | R ≥ 0,70 | `fair` |
| 5 | Còn lại | `forgetting` |

- So ngưỡng bằng R **đã làm tròn 4 chữ số** (H1): R = 0,89996 trả `retrievability: 0.9` kèm `strong`; R = 0,89994 trả `0.8999` kèm `fair`.
- Cần điều kiện `again` vì ngay sau khi đánh giá R về 1,0; nếu chỉ dựa vào R thì từ vừa bấm Quên sẽ hiện "Nhớ chắc".
- Cách nhận biết "vừa bấm Quên" trong database (H2), chỉ xét thẻ có `last_reviewed IS NOT NULL`:

  | Thẻ | Điều kiện | Ghi chú |
  |---|---|---|
  | Đã có S, D | `interval = 0` | Dưới FSRS chỉ `again` cho khoảng ôn 0. `hard`, `good`, `easy` sau đó cho ít nhất 1 ngày nên thẻ hết trạng thái này |
  | SM-2 chưa quy đổi (S, D là NULL) | `repetition_count = 0` | Không phân biệt được `again` với `hard`; chấp nhận, tự hết sau lần chấm kế tiếp dưới `fsrs` |

- Ví dụ: từ mới chấm `hard` là `strong` trong ngày. `again` rồi `hard` cùng ngày (S = 0,212) là `strong` trong ngày, `fair` sau 1 ngày (R = 0,7662), `forgetting` sau 2 ngày (R = 0,6985).
- `POST` và các `GET` dùng chung một hàm cho quy tắc này.

#### 9.4.6. Quy đổi thẻ SM-2 (F6)

Áp dụng khi `last_reviewed IS NOT NULL` và `stability IS NULL`. Lấy `interval` và `ease_factor` đang lưu:

```text
interval = 0   ->  S, D như lần ôn đầu với rating again
interval >= 1:
  S = clamp(interval, 0.001, 36500)
  D = clamp(11 - (ease_factor - 1)
            / (exp(w[8]) * S ** (-w[9]) * (exp(0.1 * w[10]) - 1)), 1, 10)
```

- Lượt chấm kế tiếp dùng S, D quy đổi làm trạng thái **trước** rồi áp §9.4.3 với `t` thật, và ghi S', D' vào database. Không cập nhật hàng loạt, không đổi `next_review` khi chưa có lượt chấm.
- Các `GET` dùng giá trị quy đổi để hiển thị tạm và không ghi database.
- Công thức theo `memory_state_from_sm2` cho FSRS-6 của dự án `fsrs-rs`, giả định SM-2 đạt mức nhớ 90% khi đến hạn.

#### 9.4.7. Cờ `SRS_ALGORITHM` (F9)

Backend đọc cờ khi khởi động; giá trị ngoài `fsrs`/`sm2` làm ứng dụng dừng ngay lúc khởi động. Client không cần biết cờ này.

| | `fsrs` | `sm2` |
|---|---|---|
| Xếp lịch `POST /flashcards/review` | §9.4.3–9.4.4 | §9.4.8 |
| `stability`, `difficulty` sau khi chấm | Ghi S', D' | Đặt cả hai về NULL, vì S, D cũ không còn khớp lần ôn mới (G2). Khi bật lại `fsrs`, thẻ được quy đổi theo §9.4.6 |
| `retrievability`, `memory`, `memoryLevel` | Có giá trị theo §9.4.5 | `null` |
| `intervalPreview` | `again` = 0 | Theo §9.4.8, `again` = 1, từ mới là `1 / 1 / 1 / 1`, có thể vượt 365 |
| `GET /flashcards/{vocabularyId}/memory` | Đủ dữ liệu | `200`, `memory: null`, `memoryLevel: null`, `curve: []`; `history` vẫn trả log nếu có |
| `POST /flashcards/memory/simulate` | Như nhau | Như nhau |
| `status` sau `again` | Luôn `learning` (G4) | Luôn `learning` (`intervalDays` = 1) |
| `review_logs` | `algorithm = fsrs` | `algorithm = sm2`, không có `predicted_r` và S/D sau; S/D trước là giá trị đang lưu, nếu có (§16.7) |

#### 9.4.8. SM-2 rút gọn (áp dụng khi `SRS_ALGORITHM=sm2`)

- Trong bảng, `r`, `i`, `ef` là `repetitionCount`, `intervalDays`, `easeFactor` **trước** lượt chấm. Chọn nhánh theo `r` cũ và luôn nhân bằng `ef` cũ. Tính với số thập phân. `round` làm tròn đến số nguyên gần nhất và làm tròn lên tại điểm giữa (`6.5 → 7`) để các lượt chấm nhất quán.

| Rating | `intervalDays` mới | `repetitionCount` mới | `easeFactor` mới |
|---|---|---|---|
| `again` | 1 | 0 | `max(1.3, ef − 0.2)` |
| `hard` | `max(1, round(i × 1.2))` | `r` | `max(1.3, ef − 0.15)` |
| `good` | `r = 0` → 1, `r = 1` → 6, `r ≥ 2` → `round(i × ef)` | `r + 1` | `ef` |
| `easy` | `r = 0` → 1, `r = 1` → 6, `r ≥ 2` → `round(i × ef × 1.3)` (O10) | `r + 1` | `ef + 0.15` |

- Dựa trên giá trị **mới**, `status = mastered` khi `intervalDays ≥ 21`. Các trường hợp còn lại dùng `review` khi `repetitionCount ≥ 2`, dùng `learning` khi nhỏ hơn 2.
- Preflight trạng thái đầu vào/kết quả trước gán hoặc flush: repetition_count/interval phải nằm trong miền INTEGER không âm của schema; EF hữu hạn, ít nhất 1.3, lưu được bởi NUMERIC hiện hành và biểu diễn hữu hạn qua trường float/JSON number của DTO; lịch phải biểu diễn được bằng datetime aware của ứng dụng/driver và timestamptz. Phép tính Decimal dùng đủ precision để không mất phần tăng/giảm EF ở giá trị lớn; giữ công thức và ROUND_HALF_UP. Arithmetic/Decimal/timedelta/timezone/datetime overflow hoặc trạng thái không lưu/serialize được là lỗi nội bộ `500 internal-error`, không phải lỗi rating hợp lệ. Không tự cap interval/repetition/EF, reset thẻ, thay đơn vị ngày hoặc mở rộng schema.

> Backend tập trung hằng số SRS của mỗi thuật toán tại một nơi và dùng các giá trị trên.

---

## 10. Hướng dẫn implement — Backend (FastAPI)

> Các đoạn dưới là **khuôn bắt buộc**. Template mặc định của skill được chỉnh 2 chỗ: `traceId` phải bằng `X-Request-Id` (không sinh UUID mới mỗi lỗi) và luôn có `errors` (null nếu không phải validation).

### 10.1. Base schema camelCase + helper

```python
# app/core/schemas.py
from typing import Generic, TypeVar
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")

class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,   # code dùng snake_case, JSON ra camelCase
        from_attributes=True,    # đọc thẳng từ SQLAlchemy model
    )

class FieldError(CamelModel):
    field: str
    message: str
    code: str

class ErrorBody(CamelModel):
    type: str
    detail: str
    trace_id: str
    errors: list[FieldError] | None = None

class ApiResponse(CamelModel, Generic[T]):
    status: bool
    message: str
    data: T | None = None
    error: ErrorBody | None = None

class PageData(CamelModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    limit: int
    total_pages: int

class ListData(CamelModel, Generic[T]):   # danh sách cố định, không phân trang
    items: list[T]

def ok(data=None, message: str = "OK") -> dict:
    return {"status": True, "message": message, "data": data, "error": None}

def paginated(items, total: int, page: int, limit: int, message: str = "OK") -> dict:
    return ok({"items": items, "total": total, "page": page, "limit": limit,
               "totalPages": -(-total // limit)}, message)
```

Router luôn khai báo `response_model=ApiResponse[XxxDto]` và **return qua `ok()` / `paginated()`**; cấm trả dict/ORM thô hay `JSONResponse` tự chế. Khi serialize cần `response_model_by_alias=True` (mặc định của FastAPI).

### 10.2. Exception thống nhất + Request ID

```python
# app/core/errors.py
import re
import uuid
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

class AppError(Exception):
    """Lỗi nghiệp vụ. Vd: raise AppError(403, "round-locked", "Round is locked")"""
    def __init__(self, status_code: int, type_: str, detail: str):
        self.status_code, self.type, self.detail = status_code, type_, detail

def _trace(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid.uuid4()))

def _body(request, status_code, message, type_, detail, errors=None, headers=None):
    # X-Request-Id đặt ngay tại đây (không chỉ ở middleware): lỗi 500 do handler của
    # `Exception` trả về có thể không đi qua middleware bên dưới.
    rid = _trace(request)
    return JSONResponse(
        status_code=status_code,
        headers={**(headers or {}), "X-Request-Id": rid},
        content={"status": False, "message": message, "data": None,
                 "error": {"type": type_, "detail": detail,
                           "traceId": rid, "errors": errors}},
    )

_RID_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")   # X-Request-Id từ client phải khớp, nếu không thì sinh mới
_HTTP_TYPES = {400: "bad-request", 401: "unauthorized", 403: "forbidden",
               404: "not-found", 405: "method-not-allowed",
               413: "payload-too-large", 429: "rate-limited"}
_CODE_MAP = {
    "missing": "REQUIRED",
    "string_too_short": "MIN_LENGTH", "too_short": "MIN_LENGTH",
    "string_too_long": "MAX_LENGTH", "too_long": "MAX_LENGTH",
    "greater_than": "MIN_VALUE", "greater_than_equal": "MIN_VALUE",
    "less_than": "MAX_VALUE", "less_than_equal": "MAX_VALUE",
    "enum": "INVALID_ENUM", "literal_error": "INVALID_ENUM", "union_tag_invalid": "INVALID_ENUM",
    "value_error": "INVALID_FORMAT", "string_pattern_mismatch": "INVALID_FORMAT",
    "uuid_parsing": "INVALID_FORMAT", "int_parsing": "INVALID_FORMAT",
    "float_parsing": "INVALID_FORMAT", "bool_parsing": "INVALID_FORMAT",
    "date_parsing": "INVALID_FORMAT", "datetime_parsing": "INVALID_FORMAT",
    "json_invalid": "INVALID_FORMAT", "string_type": "INVALID_FORMAT",
    "int_type": "INVALID_FORMAT", "bool_type": "INVALID_FORMAT",
}   # mã chưa map ⇒ INVALID_VALUE

def register_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        incoming = request.headers.get("X-Request-Id", "")
        rid = incoming if _RID_RE.match(incoming) else str(uuid.uuid4())
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return _body(request, exc.status_code, exc.type.replace("-", " ").title(), exc.type, exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else "Error"
        return _body(request, exc.status_code, detail, _HTTP_TYPES.get(exc.status_code, "bad-request"), detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]),
                   "message": e["msg"],
                   "code": _CODE_MAP.get(e["type"], "INVALID_VALUE")} for e in exc.errors()]
        return _body(request, 422, "Validation Error", "validation-error",
                     "One or more fields failed validation", errors)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        # log exc kèm traceId ở đây — KHÔNG trả chi tiết ra client
        return _body(request, 500, "Internal Server Error", "internal-error", "An unexpected error occurred")
```

Đăng ký `register_handlers(app)` ở `main.py` từ **Sprint 2** (trước mọi route). Service chỉ ném `AppError` với `type` thuộc bảng 3.3. Dependency JWT (`core/dependencies.py`) ném `AppError(401, "unauthorized", ...)`. Giới hạn body 1 MB (4.4): middleware kiểm `Content-Length` > 1 048 576 ⇒ trả `_body(request, 413, "Payload Too Large", "payload-too-large", ...)`.

### 10.3. Union câu hỏi / đáp án

```python
from typing import Annotated, Literal, Union
from pydantic import Field

class TextOption(CamelModel):  id: str; text: str

class MultipleChoiceQ(CamelModel):
    type: Literal["multiple_choice"]
    id: str; order: int; prompt: str
    image_url: str | None; audio_url: str | None
    options: list[TextOption]
# … một class cho mỗi QuestionType ở mục 8.2

QuestionDto = Annotated[Union[MultipleChoiceQ, ...], Field(discriminator="type")]
```
Request check và submit phân biệt shape Matching theo ngữ cảnh (8.3), rồi chọn biến thể AnswerDto theo `type`. Validate payload trong **JSONB** `questions.payload` khi seed bằng schema nội bộ riêng (16.2). Public DTO chỉ serialize các field được phép ở 8.2.

### 10.4. Quy ước code

| Quy ước | Chi tiết |
|---|---|
| Cấu trúc | `api (router) → services → repositories`; router **không** chứa nghiệp vụ |
| Schema | Mỗi module có `schemas/`: `XxxDto`/`XxxResultDto` (response), `XxxRequest` (request). Không dùng ORM model làm response |
| Validation | Mọi body/query là Pydantic model; `limit: int = Query(20, ge=1, le=100)` |
| Ownership | Repository nhận `user_id` từ `Depends(get_current_user)` và **luôn** lọc theo nó |
| Transaction | `submit` (round/quiz) và `flashcards/review`: 1 transaction duy nhất. Với `flashcards/review`, transaction gồm SRS + streak + `review_logs` |
| Swagger | Mỗi route có `summary`, `tags`, `responses={401,403,404,422}` dùng `ApiResponse[None]` |
| Seed | Script idempotent, **ID UUID cố định** để Android/QA tham chiếu ổn định |
| Câu hỏi | Seed bằng script sinh dữ liệu, không nhập tay (plan §12) |

### 10.5. Contract test tối thiểu (pytest)

```python
def assert_envelope(body: dict, *, ok: bool):
    assert set(body) == {"status", "message", "data", "error"}
    assert body["status"] is ok
    if ok:
        assert body["error"] is None
    else:
        assert body["data"] is None and body["error"] is not None

def assert_error(body: dict, type_: str):
    assert_envelope(body, ok=False)
    assert body["error"]["type"] == type_
    assert body["error"]["traceId"]
```
Mỗi endpoint cần ≥ 1 test happy path (`assert_envelope`) và ≥ 1 test lỗi (`assert_error`). Test bắt buộc thêm: không có key snake_case trong JSON; `limit=101` ⇒ 422; không có `correctAnswer`/`explanation` trong `GET` câu hỏi; `check` Round `locked` ⇒ 403; nộp Round làm tụt sao ⇒ sao giữ nguyên; `scorePercent` 69.96% ⇒ `passed=false`; response `500` (dùng `TestClient(app, raise_server_exceptions=False)`) vẫn có header `X-Request-Id` = `error.traceId`; `X-Request-Id` client gửi sai định dạng bị thay bằng UUID mới; mỗi `code` ở 3.2 có ≥ 1 test sinh ra nó; Vocabulary Quiz `submit` 1 câu ⇒ `422`; Level đã có tiến độ vẫn `unlocked` sau khi đổi `selectedLevelId`.

---

## 11. Hướng dẫn implement — Android (Kotlin)

DTO đặt ở `data/` (theo cấu trúc plan §7.2), map sang model `domain/`. **Không** để DTO lọt lên UI.

### 11.1. Cấu hình JSON

```kotlin
val json = Json {
    ignoreUnknownKeys = true    // Backend thêm field ≠ breaking
    explicitNulls = true        // luôn mong field xuất hiện (null nếu không có)
    encodeDefaults = false      // mặc định — KHÔNG bật: request "cập nhật một phần" phải bỏ field không đổi (11.4)
    coerceInputValues = true    // enum lạ -> default UNKNOWN (cũng biến null ở field non-null thành default → log cảnh báo ở bản debug)
    classDiscriminator = "type"
}
```

### 11.2. Envelope dùng chung

```kotlin
@Serializable
data class ApiResponse<T>(
    val status: Boolean, val message: String,
    val data: T? = null, val error: ApiError? = null,
)

@Serializable
data class ApiError(
    val type: String, val detail: String,
    val traceId: String? = null, val errors: List<FieldError>? = null,
)

@Serializable data class FieldError(val field: String, val message: String, val code: String)
@Serializable data class PageData<T>(val items: List<T>, val total: Int, val page: Int, val limit: Int, val totalPages: Int)
@Serializable data class ListData<T>(val items: List<T>)
```

Retrofit: `suspend fun login(@Body r: LoginRequest): Response<ApiResponse<AuthResultDto>>`. Với HTTP non-2xx parse `errorBody()` bằng cùng `ApiResponse<Unit>`. Repository đổi mọi kết quả sang `NetworkResult.Success / NetworkResult.Error(type, detail, traceId, fieldErrors)` (đã có ở `core/network`). **UI chỉ dựa vào `error.type`** (bảng 3.3). `AuthInterceptor` gắn Bearer; khi nhận `error.type == "unauthorized"` ⇒ xóa token và phát sự kiện điều hướng Login (xem 4.2).

### 11.3. Enum an toàn & union

```kotlin
@Serializable
enum class ContentStatus {
    @SerialName("locked") LOCKED,
    @SerialName("unlocked") UNLOCKED,
    @SerialName("completed") COMPLETED,
    UNKNOWN,
}
// Dùng: val status: ContentStatus = ContentStatus.UNKNOWN  (default để coerceInputValues hoạt động)

@Serializable
sealed interface QuestionDto { val id: String; val order: Int; val prompt: String }

@Serializable @SerialName("multiple_choice")
data class MultipleChoiceQuestionDto(
    override val id: String, override val order: Int, override val prompt: String,
    val imageUrl: String?, val audioUrl: String?, val options: List<TextOptionDto>,
) : QuestionDto
// … một class cho mỗi QuestionType ở mục 8.2
```
Câu hỏi có `type` lạ (Backend thêm loại mới sau này) ⇒ hiển thị "Cập nhật ứng dụng để tiếp tục", **không crash**. Cấu hình `polymorphicDefaultDeserializer` để rơi vào `UnknownQuestionDto`.

### 11.4. Quy ước

- Field `T | null` ⇒ `val x: T?`; không đặt default "giả" (`""`, `0`) để che null.
- Thời gian parse bằng `java.time` (`Instant`/`OffsetDateTime`, bật desugaring); không parse thủ công.
- Không tính sao / unlock / streak / điều kiện mở khóa ở client; chỉ render `status`, `stars`, `unlocks`, `streak` từ Backend.
- **Disable nút "Nộp"/"Swipe" khi đang gọi API** (submit chưa có Idempotency-Key — tránh bấm đúp làm `attempts` tăng 2).
- Round: gọi `check` từng câu để hiển thị đúng/sai; **luôn** gom `answers` và `submit` cuối bài (điểm do server tính lại, không tin `check`). Nếu `check` lỗi mạng, vẫn cho làm tiếp và chỉ hiển thị kết quả sau `submit`.
- Matching gom `pairs` và `attempts` theo 8.3. Pha sửa lỗi đọc `results[].pairResults` và gọi lại `check`; dùng nguyên kết quả của lần submit pha chính.
- Lưu `answers` của lượt đang làm trong ViewModel; app bị kill thì làm lại từ `GET /rounds/{id}` (Round 1 vẫn giữ tiến độ nhờ `vocabulary-action`).
- Gửi `fcmToken` lên `POST /notifications/device-token` sau mỗi lần đăng nhập và mỗi `onNewToken`.
- Request kiểu "cập nhật một phần" (`PUT /profile`): mọi field khai báo `val x: T? = null` và **không** bật `encodeDefaults`, để field không đổi bị bỏ khỏi JSON thay vì gửi `null` (⇒ `422`, 2.4).
- Sau `PUT /auth/change-password` thành công: thay `accessToken` bằng token mới trong `data` (token cũ đã bị vô hiệu, 4.1).

### 11.5. FSRS — hợp đồng cho Android 🚧 (FSRS-AND-01 → 06)

**Trạng thái backend:** FSRS-BE-05 và FSRS-BE-06 đã xong, đủ API cho FSRS-AND-01 đến AND-05.

**DTO.** Mở rộng các DTO hiện có, không tạo DTO song song:

| DTO | Field thêm |
|---|---|
| `FlashcardDto` | `retrievability: Double? = null`, `memoryLevel: MemoryLevelDto? = null`, `intervalPreview: IntervalPreviewDto? = null` |
| `FlashcardLibraryItemDto` | `intervalDays: Int? = null`, `retrievability: Double? = null`, `memoryLevel: MemoryLevelDto? = null` |
| `FlashcardReviewResultDto` | `memory: MemoryStateDto? = null`, `memoryLevel: MemoryLevelDto? = null` |

DTO mới dùng đúng tên ở §6.11, nullable theo §7.7. Riêng `Sm2SimulatedReviewDto`: `easeFactor: Double?`, `intervalDays: Int?`, `nextReviewDay: Int?` (I2). JSON thật cho test: `docs/acceptance/fsrs-api-fixtures/`.

| Nội dung | Quy tắc |
|---|---|
| Nullable | Mọi field thêm vào DTO cũ đều nullable, mặc định `null`. App phải chạy được với backend chưa có field mới. Backend chưa có endpoint `memory`/`simulate` trả `404 not-found`: hiện trạng thái lỗi bình thường, không crash |
| Enum | `memoryLevel` và `rating` trong response có `UNKNOWN`. Gặp `UNKNOWN` hoặc `null` thì ẩn phần hiển thị mức nhớ (với `rating`: ẩn nhãn của dòng lịch sử đó). `SrsRatingDto` hiện có chỉ dùng cho request, nên `rating` trong response dùng enum riêng để không bao giờ gửi `UNKNOWN` lên server |
| Phần trăm | `floor(retrievability × 100)`, để 0,899 không hiện thành 90%. Tính qua số nguyên: `(retrievability * 10000).roundToInt() / 100`, vì nhân trực tiếp bằng `Double` có thể ra thiếu 1 (`0.58 * 100` = 57,99…) |
| Mức nhớ | Dùng `memoryLevel` của server, không tự so ngưỡng. Luôn có chữ kèm màu |
| Vừa bấm Quên | `memoryLevel = forgetting` **và** `intervalDays = 0`: hiện "Cần ôn lại hôm nay", **không** hiện 100%. Áp dụng cho kho từ, hàng đợi ôn, kết quả chấm và màn chi tiết. `forgetting` với `intervalDays` khác 0 hoặc `null`: hiện "Sắp quên" |
| SM-2 vượt phạm vi | Ba field SM-2 của mô phỏng cùng `null` (I2): hiện "Vượt quá phạm vi" (tiếng Anh: "Out of range") thay cho khoảng ôn, không hiện 0 hay để trống |
| Kịch bản mô phỏng | Ba chuỗi có sẵn "Nhớ tốt", "Hay quên", "Bỏ học 30 ngày" lấy từ bảng ở §7.7. App chỉ giữ `day` và `rating`; mọi kết quả lấy từ server |
| Khoảng ôn | Bảng "Chuỗi khoảng ôn" bên dưới |
| Thiếu preview | `intervalPreview = null` thì ẩn chữ, giữ nguyên kích thước 4 nút |
| Đường cong | Nối các điểm server trả, không tự tính công thức. Mỗi `segment` vẽ riêng để thấy bước nhảy khi ôn lại. Mốc "hôm nay" ở `elapsedDays`; ẩn mốc nếu nằm ngoài điểm cuối |
| Mô phỏng | Chờ khoảng 250 ms sau thao tác cuối rồi mới gọi; hủy request cũ để kết quả không về sai thứ tự |
| Preview lệch | Qua nửa đêm, kết quả `POST` có thể khác preview. Kết quả `POST` là chuẩn |
| Phiên ôn sau khi bấm Quên | Thẻ `again` vẫn đến hạn trên server. `FlashcardViewModel` hiện nạp trước cả hàng đợi và cho mỗi thẻ chấm đúng một lần, nên hết lượt **chưa chắc** đã hết thẻ. Hết lượt thì gọi lại `GET /flashcards/review`: `total > 0` ⇒ cho ôn tiếp, `total = 0` ⇒ màn hoàn thành. Không tự chèn lại thẻ cũ vì `intervalPreview` của nó đã lỗi thời |
| `easeFactor` | Giữ trong DTO, không hiển thị |

**Xác minh lượt ôn khi mất phản hồi (FSRS-AND-06).** Nếu Android chưa thể kết luận kết quả của `POST /flashcards/review`, khóa bốn nút và tự gọi `GET /flashcards/{vocabularyId}/memory` cho đúng thẻ. So thời điểm `lastReviewedAt` với giá trị của thẻ trước khi gửi.

| Kết quả xác minh | Hành vi Android |
|---|---|
| Thời điểm mới hơn, hoặc từ `null` thành một thời điểm hợp lệ | Tính lượt theo nút vừa bấm và sang thẻ kế tiếp. Áp dụng cả khi thẻ `again` vẫn đến hạn. Khi hết lượt hiện tại, kiểm tra hàng đợi như thường lệ |
| Cùng thời điểm hoặc cả hai giá trị là `null` | Giữ đúng thẻ và mặt đáp án, mở bốn nút và báo lượt chưa lưu. Nếu POST hết thời gian chờ, đợi thêm một nhịp ngắn rồi đọc lại trước khi mở nút |
| `404 not-found` cho từ đã bị gỡ khỏi kho | Bỏ qua thẻ, giữ tiến độ của các lượt còn lại |
| Không đọc được hoặc thời điểm thiếu nhất quán | Giữ thẻ, cho kiểm tra lại bằng GET hoặc về kho từ |

Lỗi chắc chắn chưa mở được kết nối cho phép bé chọn lại ngay. Lỗi 5xx và phản hồi 2xx không đọc được vẫn cần xác minh. Android chỉ gửi POST khi bé bấm nút và bỏ kết quả xác minh khi thoát màn hoặc đổi tài khoản. Hai lần đọc vẫn có thể bỏ sót lượt đến quá muộn hoặc chịu ảnh hưởng của một lượt khác từ thiết bị cùng tài khoản. FSRS-P1-B cần mã lượt do client gửi để server nhận diện từng lần chấm.

**Chuỗi khoảng ôn.** `n` là số ngày server trả. Ngôn ngữ theo thiết bị: màn ôn và kho từ đã có đủ tiếng Anh (`values/`) và tiếng Việt (`values-vi/`), nên chuỗi mới phải thêm ở cả hai.

| `n` | Tiếng Việt | Tiếng Anh |
|---|---|---|
| 0 | Hôm nay | Today |
| 1–29 | {n} ngày | {n} day(s), dùng `plurals` |
| 30–364 | {round(n/30)} tháng | {round(n/30)} month(s) |
| 365 | 1 năm | 1 year |
| > 365 (chỉ khi `SRS_ALGORITHM=sm2`) | {round(n/365)} năm | {round(n/365)} year(s) |

`round` ở bảng này là làm tròn nửa lên (`roundToInt()` của Kotlin): 45 ngày → 2 tháng.

**Mức nhớ.** Theo skill `owla-design-system`: chip bo 12dp, chữ Caption 14sp, màu lấy từ token, đủ Light/Dark, touch target ≥ 48dp nếu bấm được.

| `memoryLevel` | Tiếng Việt | Tiếng Anh | Role màu |
|---|---|---|---|
| `not_reviewed` | Chưa ôn | Not reviewed | Trung tính (Ink muted, viền Border) |
| `forgetting` | Sắp quên; khi `intervalDays = 0` dùng "Cần ôn lại hôm nay" | Fading / Review again today | Danger |
| `fair` | Tạm nhớ | Fair | Secondary, chữ Ink |
| `strong` | Nhớ chắc | Strong | Success |

`fair` không dùng Accent vì skill cấm đặt Accent cạnh Danger để biểu thị trạng thái. Chữ Success/Danger trên nền sáng dùng bản shadow. Skill chưa ghi vai trò "mức nhớ" cho Secondary: FSRS-AND-03 bổ sung vào skill trước khi code.

**Trạng thái màn hình tối thiểu cần test (MockWebServer):** backend cũ không có field mới; `memory: null` với `not_reviewed`; mọi field FSRS `null` (`sm2`); `forgetting` với `intervalDays = 0` và với `intervalDays` lớn hơn 0; `memoryLevel` lạ; SM-2 vượt phạm vi (`null`); `history: []`; thẻ ôn đúng một lần (`predictedRetrievability: null`); `404 not-found`; `422` của `simulate`; mất mạng.

---

## 12. Quy trình thay đổi contract

**Receipt ủy quyền S10-BE-13 (2026-12-06):** User yêu cầu review/chốt nội dung contract và đã duyệt N01–N12. Codex thực hiện review kỹ thuật và chốt v1.5.4 trong working tree theo quyền đó, đóng G01 health root. Đây không là xác nhận teammate đã review/approve hoặc Git PR đã merge. [Receipt/fingerprints/phạm vi runtime](docs/backend/sprint-10-be13-review-runtime.md). Quy trình Git dưới đây vẫn giữ, chưa được thực hiện trong task này.

1. **Contract-first:** muốn thêm/sửa endpoint → mở PR chỉ sửa `api-contract.md` (label `contract`) **trước khi** code. Backend Dev và Android Dev cùng approve; Leader merge.
2. Sau merge: Backend implement và export `openapi.json` vào `docs/api/openapi.json`; Android cập nhật DTO **trong cùng sprint**.
3. Mỗi thay đổi ghi vào **Changelog** và tăng phiên bản (SemVer: *major* = breaking, *minor* = thêm endpoint/field, *patch* = sửa tài liệu).

| Loại | Ví dụ | Quy trình |
|---|---|---|
| ✅ Non-breaking | Thêm field response, thêm endpoint, thêm giá trị enum *(Android đã có `UNKNOWN`)*, nới ràng buộc | Merge nhanh; báo trong chat |
| ❌ Breaking | Xóa/đổi tên field, đổi kiểu, thêm field **request bắt buộc**, bỏ giá trị enum, `T?` → `T`, đổi shape mảng, đổi `error.type` | **Cấm** trong `v1` sau khi Android đã tích hợp. Thêm field mới song song → đánh dấu cũ `deprecated` (ghi ngày gỡ) → gỡ sau ≥ 1 sprint, hoặc mở `/api/v2` |

4. **Lint:** thêm **Spectral** (`spectral:oas`) vào job `lint` của GitHub Actions (Sprint 11) — PR vi phạm contract không merge được vào `develop`.
5. Bổ sung vào **Definition of Done** của task có API: *"Endpoint khớp `api-contract.md`, Swagger khớp, có contract test."*
6. Sprint 12 ("rà soát API khớp contract") dùng chính file này làm checklist đối chiếu.

---

## 13. Lộ trình endpoint theo Sprint

Bám task.md. Số # theo mục 5.

| Sprint | Backend | Android | Endpoint |
|---|---|---|---|
| 2 | Skeleton + `ok()/paginated()` + exception handlers + request-id middleware | `ApiResponse`, `NetworkResult`, `AuthInterceptor` (khung) | 1 |
| 3 | Auth, Level seed, Profile | Splash, Register, Login, Choose Level, Home skeleton (nút Đăng xuất tạm) | 2–5, 7–9 *(`LevelDto.stars/topicsCompleted` = 0 đến Sprint 4)* |
| 4 | Topic, Lesson, `UserTopicProgress`, Home (bản nháp) | Topic list, locked/unlocked, Home thật | 10–12, 27 *(Home rút gọn: `username`, `level`, `currentTopic`; field còn lại `null`/`0`. `GET /lessons/{id}` tạm trả `rounds: []` đến Sprint 5; `roundsTotal = 5`, `roundsCompleted = 0` đến khi bật ghi tiến độ Round 1–2)* |
| 5 | Activity/Question, Round 1–2, `vocabulary-action`, `check` | Round1/Round2 UI, feedback đúng/sai | 13–16 (loại `learn_card`, `multiple_choice`, `picture_choice`) *(Round 1–2 ghi progress, unlock Round kế tiếp và streak theo 7.5.1)* |
| 6 | C2/C7, `fill_blank`, `translate` (token hoặc text), `sentence_order`; mở rộng scoring/transaction/progress/unlock/streak từ Round 1–2 | Round3/Round4 UI, tích hợp DTO C2/C7 | 12–16 (đơn vị chấm ở GET Lesson/Round, mở rộng check/submit) |
| 7 | Round 5 hỗn hợp, hoàn thành/mở khóa Topic và Level, hoàn thiện các luồng dùng chung | Result screen, Retry, unlock flow | 14 đầy đủ, 26 (bản nháp) — **Checkpoint 3** |
| 8 | C3, SRS và kho/ôn Flashcard, Vocabulary có quyền Topic, lấy đề và nộp Vocabulary Quiz, mở rộng nguồn của check | Practice, kho/ôn Flashcard, Vocabulary Quiz | 17–21 và 20a (6 API), 16 (mở rộng `vocabulary_quiz`) |
| 9 | Grammar (4 endpoint và check), C6/Progress đầy đủ, đồng bộ Home/Profile, rà edge cases SRS đã chốt | Grammar UI, Progress, Home đầy đủ | 22–25, 26, 27; 16 mở rộng Grammar; 7–8 đồng bộ thống kê |
| 10 | Notifications + FCM, Device Sync, nghiệm thu đổi mật khẩu P0, rà soát chuẩn envelope | FCM, deep-link, Notification Settings, thay token sau đổi mật khẩu | 28–30, 6 (P0) — **Checkpoint 4** |
| 11–12 | Docker/CI/Deploy, Spectral, rate-limit (P1) | Release build | — |
| FSRS (trước Sprint 11) | Lõi FSRS-6, migration `review_logs`, cờ `SRS_ALGORITHM`, API trí nhớ và mô phỏng | Khoảng ôn dưới 4 nút, mức nhớ trong kho từ, màn Trí nhớ của từ, Phòng thí nghiệm trí nhớ | 20a, 20, 21 (thêm field), 21a, 21b — trạng thái từng phần ở §1.3 |

---

## 14. Checklist review PR

**Contract**
- [ ] Endpoint, method, path, status, tên field **khớp** file này (không tự thêm/bớt)
- [ ] Response qua `ok()` / `paginated()`; đủ 4 key `status/message/data/error`
- [ ] Status/data theo từng endpoint §5/§7: chỉ `register` trả `201`; `DELETE` trả `204`; logout/device-token/reset-password giữ `200 + data:null`; change-password/submit/check/review giữ DTO tương ứng, không đổi về null
- [ ] JSON & query param đều camelCase, ID tài nguyên là UUID; ID option/cặp/token theo 8.3, ngày theo 2.3
- [ ] Field nullable trả `null` khi không có giá trị; kiểm ngoại lệ field theo type/ngữ cảnh ở 2.4, mảng rỗng là `[]`
- [ ] Enum đúng giá trị mục 6.1

**Lỗi**
- [ ] Chỉ dùng `error.type` có trong bảng 3.3; `traceId` = `X-Request-Id` (kể cả response `500`)
- [ ] Validation trả `422` + `errors[]` có `field/message/code`
- [ ] Không lộ stack trace / SQL / đường dẫn nội bộ

**Bảo mật**
- [ ] Endpoint (trừ Public) có `Depends(get_current_user)`
- [ ] Query dữ liệu user lọc theo `userId` từ token
- [ ] `limit ≤ 100`; không trả `passwordHash`/FCM token
- [ ] `GET` câu hỏi **không** chứa đáp án/`isCorrect`/`explanation`; `check` kiểm quyền mở khóa. Matching check/submit chỉ trả kết quả đúng/sai theo 6.10
- [ ] Không log JWT/password

**Nghiệp vụ**
- [ ] Sao/unlock/streak tính ở backend theo mục 9; so các ngưỡng 70/80/100% bằng số nguyên
- [ ] `submit` nằm trong 1 transaction; sao không giảm khi làm lại
- [ ] Mẫu số theo D21: Round/Grammar quiz bộ câu cố định, Round đếm đơn vị theo 9.1 trên GET Lesson/GET Round/submit; Vocabulary Quiz `submit` kiểm `answers.length`, ID thuộc kho, không trùng
- [ ] Sprint 8 đáp ứng nghiệm thu cho 6 API và nhánh check Vocabulary Quiz ở §16.5. Backend Dev và Android Dev review contract theo §12 trước bước triển khai.
- [ ] FSRS: công thức chỉ nằm trong `fsrs_core.py`, đối chiếu `py-fsrs` đạt; `app/` không import package `fsrs`; số ngày tính theo ngày lịch Việt Nam (F2)
- [ ] FSRS: `again` ⇒ `interval = 0` và thẻ còn trong hàng đợi; `intervalPreview` khớp kết quả `POST` cùng ngày; `memoryLevel` so bằng R đã làm tròn 4 chữ số (H1)
- [ ] FSRS: `GET` không ghi database, kể cả thẻ SM-2 chưa quy đổi; `simulate` không đọc/ghi tiến độ; SRS + streak + `review_logs` cùng transaction
- [ ] FSRS: test cả hai giá trị `SRS_ALGORITHM`; Android không tự tính R, khoảng ôn hoặc mức nhớ (§11.5)

**Tài liệu & Test**
- [ ] Swagger có `summary`, `tags`, response `401/403/404/422` liên quan
- [ ] Có contract test (happy + lỗi); build/lint pass
- [ ] Android DTO khớp (`ignoreUnknownKeys`, nullable đúng, enum có `UNKNOWN`)

---

## 15. Open items

Cần Backend Dev + Android Dev **mỗi người xác nhận rõ ràng** (comment OK hoặc phản đối trong PR/issue) **trong Sprint 1** hoặc trong PR contract của sprint chốt mục đó. Thiếu phản hồi thì Leader hỏi trực tiếp — **không** coi là đồng ý ngầm:

| # | Câu hỏi | Mặc định đã chốt | Ảnh hưởng nếu đổi |
|---|---|---|---|
| O1 | D11 — 1 Topic = đúng 1 Lesson, 1 Lesson = 5 Round | Có | Nếu 1 Topic nhiều Lesson: phải định nghĩa lại unlock và `roundsTotal`; breaking |
| O2 | D12 — Round 1 đạt 100%/3⭐ khi swipe hết thẻ | Có | Nếu muốn mini-check, thêm câu hỏi vào Round 1 — không đổi shape |
| O3 | D13 — phương thức nhập của `translate`/`sentence_order` | Chốt Sprint 6: `translate` nhận token hoặc text cùng `type = "translate"`, `sentence_order` dùng token | Chi tiết request ở 8.3 |
| O4 | D14 — Lần đầu chọn bất kỳ Level; Level 1 luôn mở | Có | Ảnh hưởng quy tắc `levels.status` (9.2) |
| O5 | D7 — Access token 7 ngày, không refresh | Có | Thêm refresh token = non-breaking nhưng cần bảng + 1 endpoint |
| O6 | Liệt kê và gỡ từ trong kho Flashcard | Sprint 8 chốt `GET /flashcards` (C3). MVP gỡ qua Undo của C1. `intervalPreview` (C8) chuyển sang P0 ngày 2026-12-22, xem §1.3 | API xóa riêng, nếu bổ sung sau MVP, cần review theo §12 |
| O7 | Vocabulary Quiz bắt buộc theo `topicId` | Có | Quiz toàn cục/theo flashcard = thêm query param (non-breaking) |
| O8 | Rate limit (429) | **Đã triển khai cho `register` và `login`** (S11-BE-07, §7.2). Luồng quên mật khẩu không trả 429; các endpoint khác chưa giới hạn | Thêm endpoint khác = non-breaking, dùng lại `rate-limited` |
| O9 | D22 / 9.2 — Level đã có tiến độ không bị khóa lại khi đổi Level | Có | Nếu bỏ: user chọn nhảy Level rồi đổi Level sẽ mất truy cập Level đã học |
| O10 | 9.4.8 (SM-2) — `easy` = `round(interval × ef × 1.3)` ở nhánh `repetitionCount ≥ 2` (bản cũ chỉ ghi `interval × 1.3`) | Có | Hằng số ở config backend; không đổi shape |
| O11 | 7.9 — `vocabulary.inFlashcard` = tổng mọi từ trong flashcard (gồm `learning`/`review`/`mastered`) | Có | Chỉ đổi cách đếm; không đổi shape |
| O12 | Kho Vocabulary Quiz nhỏ hơn `count` (§7.6) | Sprint 8 chốt ≥ 20 câu hợp lệ mỗi Topic. Thiếu câu ⇒ `422 validation-error`, `errors[].field = count`, `code = INVALID_VALUE` | Giữ số câu người dùng chọn và dùng lại envelope lỗi hiện có |
| O13 | Phạm vi `lessonsTotal`, `lessonsAttempted`, mẫu số `averageBestScorePercent` | **Đã chốt (User, 2026-12-01, S9-BE-09):** total là toàn bộ GrammarLesson, kể cả Level khóa/chưa chọn/bài chưa có Quiz. Attempted đếm distinct bài có Grammar attempt của user, gồm điểm 0/nộp trắng; không lọc Level và không phụ thuộc QuizAnswer. Average = AVG(MAX score mỗi bài đã làm), bỏ bài chưa làm khỏi mẫu số; chưa làm → null, toàn best=0 → 0.0; Decimal half-up 1 chữ số. Submit vẫn floor | Chi tiết §7.9. Không áp bộ lọc quyền của GET Grammar lên thống kê lịch sử; không đổi O14/O15/O16 |
| O14 | Số câu Practice/Quiz, phân bổ dạng câu, thứ tự bài giữa Level, bộ Grammar rỗng | **Bộ rỗng đã chốt riêng (User, 2026-12-01):** GET 200 với metadata/0/[] (S9-BE-06); submit sau auth/quyền trả 500 internal-error, không history/streak (S9-BE-08). Số câu/phân bổ chung vẫn mở; 5/10 và 6 bài chỉ minh họa, manifest S9-BE-03 không buộc mọi bài tương lai | GET và submit có chính sách riêng tại §7.8, không áp giới hạn Vocabulary Quiz cho Grammar |
| O15 | Grammar `answers: []` và history cho câu bỏ qua | **Đã chốt (User, 2026-12-01, S9-BE-08):** bộ Quiz không rỗng cho phép []; mẫu số D21, câu thiếu sai, results đủ bộ theo UUID tăng dần với feedback; một attempt, chỉ lưu QuizAnswer cho answer thực sự gửi/hợp lệ (text rỗng hợp lệ vẫn lưu). [] lưu 0 answer và touch streak cùng transaction. `quiz_answers.answer` giữ NOT NULL JSON object, không bịa AnswerDto hoặc row câu thiếu | Số QuizAnswer có thể nhỏ hơn mẫu số Quiz. Coverage history khác results; không áp quyết định này lên Vocabulary Quiz/Round. Chi tiết §7.8/§6.10 |
| O16 | SRS vượt miền số lưu trữ sau nhiều rating, hoặc thời gian server lùi | **Đã chốt (User, 2026-12-01, S9-BE-12):** mỗi rating hợp lệ tính nối tiếp kể cả cùng ngày/cùng timestamp; now nhỏ hơn last_reviewed khác NULL → 500 internal-error an toàn. Preflight miền INTEGER/NUMERIC, EF hữu hạn và DTO number, datetime/driver; không biểu diễn/lưu được → 500 an toàn. SRS/streak cùng transaction và rollback toàn bộ khi lỗi; đọc trạng thái mới nhất sau khóa | Chi tiết §7.7/§9.4.1/§9.4.8. Vẫn áp dụng khi chạy FSRS; riêng khoảng ôn FSRS có trần 365 ngày theo F7. Với SM-2: giữ quyền review tương lai/NULL, công thức/làm tròn; không cap/reset/backfill/migration/cooldown/idempotency/retry tự động, không đổi chính sách đọc streak hay O13/O14/O15 |

---

## 16. Việc cần cập nhật ở task.md & ERD

**Cập nhật task.md (Sprint 1):**
- [ ] Sprint 3 — thay ví dụ lỗi `{"detail","code"}` bằng envelope ở mục 3; thêm `POST /auth/logout` vào task Backend + Android.
- [ ] Mọi chỗ `level_id` trên URL/body ⇒ `levelId`, `vocabulary_id` ⇒ `vocabularyId`.
- [ ] Sprint 5 — thêm task `POST /questions/{id}/check` (Backend) và gọi `check` từng câu (Android).
- [ ] Sprint 8 — đối chiếu các task triển khai với §7.6–7.7 và §16.5, gồm C3, O12, mở rộng check cho Vocabulary Quiz và lịch sử quiz. Cột ngày thêm của C3 đã có trong migration Sprint 5.
- [ ] Sprint 9 — triển khai 4 API Grammar và check theo §7.8, C6/§7.9, đồng bộ Profile/Home và chốt O13–O16; bổ sung `GrammarApi` tương ứng. Rà soát hiện trạng ở §16.6, không coi cập nhật contract là nghiệm thu API.
- [ ] Streak — đối chiếu tích hợp Round 1–5 (Sprint 7), Vocabulary Quiz/Flashcard (Sprint 8) và Grammar Quiz (Sprint 9) theo §9.3; round_type Round 5 = `review`. Bằng chứng code hiện tại ở §16.6, ghi chú này không thay nghiệm thu DB.
- [ ] Sprint 4 — sửa quy tắc "Topic đầu mỗi Level mặc định unlocked" theo 9.2.
- [ ] Sprint 4/5 — ghi rõ "1 Topic = 1 Lesson = 5 Round" (D11).
- [ ] Sprint 5 — tạo 45 Activity (5/Lesson), UUID cố định; seed Vocabulary (10 từ/Topic) + bộ câu cố định Round 1 (10 `learn_card`) và Round 2 (5 `multiple_choice` + 5 `picture_choice`, D23) của ít nhất 1 Topic; file media nằm trong `static/media` (D24). Nội dung Round 5/Grammar quiz seed ở sprint triển khai tương ứng, vẫn tuân D21; không bắt buộc hoàn thành trong Sprint 5. Sprint 8 — validate `answers` Vocabulary Quiz theo 7.6.
- [ ] Sprint 10 — nghiệm thu `change-password` P0 trả `AuthResultDto`, token mới dùng được/token cũ vô hiệu + cột `users.password_changed_at` (4.1); source đã có không đồng nghĩa đã đạt acceptance (S10-BE-10, kế hoạch Sprint 10).

**Cập nhật ERD / Data Model theo sprint triển khai:**

| Bảng | Thay đổi | Lý do |
|---|---|---|
| `vocabularies` | Thêm `phonetic` **NOT NULL**; `part_of_speech`, `meaning` (tiếng Việt), `audio_url` **NOT NULL**; `image_url` nullable. `image_url`/`audio_url` lưu **đường dẫn tương đối** (D24) | Round1Screen hiển thị phiên âm + nút nghe (D23) |
| `grammar_lessons` | Thêm `order_index`; `explanation`, `example` lưu Markdown | Sắp xếp + render Markdown |
| `questions` | Thêm `type`, `prompt`, `explanation` (nullable), `payload` (JSONB: options/tokens/pairs/đáp án chấp nhận), `source` (`round`/`vocabulary_quiz`/`grammar`), `purpose` (`practice`/`quiz`, chỉ grammar), `activity_id`/`topic_id`/`grammar_lesson_id` (đều nullable, đúng 1 cái có giá trị theo `source`) | Một bảng câu hỏi cho mọi nguồn (D9, D10) |
| `quiz_attempts` | Sprint 8 tạo `id` (UUID PK), `user_id` (FK → `users.id`), `kind`, `topic_id` (nullable, FK → `topics.id`), `grammar_lesson_id` (nullable, FK ở Sprint 9), `total_questions`, `correct_count`, `score_percent` (một chữ số thập phân), `completed_at` (timestamptz) | Lịch sử theo user, phục vụ `GET /progress` và thống kê Grammar ở Sprint 9 |
| `device_tokens` | `id` (UUID PK), `user_id` (FK → `users.id` ON DELETE CASCADE), `fcm_token` (`varchar(4096)`), `platform` (chỉ `android`), `generation`, `registration_revision` (đều ≥ 1), `created_at`, `updated_at`. `fcm_token` duy nhất toàn hệ thống nhờ **unique index trên hàm băm** `device_token_fingerprint(fcm_token)`, vì token dài vượt giới hạn của index B-tree thường | Upsert token (7.10) |
| `answers` | **Bỏ** (đáp án nằm trong `questions.payload`) | D19 |
| `user_progress` | **Bỏ** (tiến độ tổng hợp tính từ các bảng chi tiết) | D20 |
| `quiz_answers` | Sprint 8 tạo `id` (UUID PK), `attempt_id` (FK → `quiz_attempts.id`), `question_id` (FK → `questions.id`), `is_correct`, `answer` (NOT NULL JSONB object theo `AnswerDto`), `UNIQUE(attempt_id, question_id)` | Lịch sử câu trả lời của user. Grammar (O15/S9-BE-08) chỉ lưu câu thực sự gửi/hợp lệ, không row câu thiếu; count có thể nhỏ hơn quiz_attempts.total_questions hoặc bằng 0. Không thay chính sách Vocabulary Quiz |
| `user_round_progress` | Khóa chính `(user_id, round_id)`, không có cột `id` hay UNIQUE riêng | Chống trùng dòng |
| `user_vocabulary_progress` | Đã có PK `(user_id, vocabulary_id)` và hai cột timestamptz nullable `added_to_flashcard_at`, `next_review` từ migration `f2b8d6a30c95`. Quy tắc NULL và reset ở §7.5/§7.7. Migration `e7b31f5c9a48` (FSRS-BE-03) thêm `stability`, `difficulty` (§16.7) | Dùng lại storage Sprint 5 cho C1/C3; trạng thái FSRS |
| `review_logs` | Tạo ở FSRS-BE-03, migration `e7b31f5c9a48`, chi tiết §16.7 | Lịch sử ôn cho `GET .../memory`, đo độ chính xác, tối ưu tham số offline (F8) |
| `lessons` | Có `title`, `description`, `order_index` | `LessonSummaryDto` |
| `topics` | Thêm `theme_key` (`String(50)`, NOT NULL, mặc định `default`) | `TopicDto.themeKey` (C4) |
| `user_topic_progress` | Khóa chính `(user_id, topic_id)` (chống trùng dòng); `status` ∈ `locked`/`unlocked`/`completed`; `stars` ∈ 0–15 (5 Round × 3⭐, 6.4) | Giữ trạng thái/sao theo Topic; không có dòng ⇒ trạng thái suy ra theo 9.2 |
| `users` | Thêm `password_changed_at` (timestamptz, nullable) | Mốc thời gian đổi mật khẩu, chỉ để kiểm tra lại; không dùng để vô hiệu token (4.1) |
| `users` | Thêm `auth_version` (`bigint` NOT NULL, mặc định `0`, CHECK `auth_version >= 0`), migration `c2d8a7e941f0` | Phiên bản đăng nhập, so với claim `av` của JWT. Đổi hoặc đặt lại mật khẩu tăng thêm 1 trong cùng transaction; `av` khác giá trị đang lưu ⇒ `401 unauthorized` (4.1). Cột nội bộ, không API nào trả ra |
| `password_reset_requests` | Tạo mới: `id` (UUID PK), `user_id` (UUID FK → `users.id` ON DELETE CASCADE, not null), `otp_hash` (not null), `otp_expires_at` (timestamptz, not null), `attempts` (int, not null, default 0), `reset_token_hash` (nullable), `reset_token_expires_at` (timestamptz, nullable), `consumed_at` (timestamptz, nullable), `created_at` (timestamptz, not null, default now UTC); index `(user_id, created_at)` và index `reset_token_hash` | Luồng quên mật khẩu bằng OTP qua email & opaque reset token dùng 1 lần (7.2) |

**Bảng khác đang có trong database** (đối chiếu DB dev ở revision `e7b31f5c9a48`, FSRS-BE-08). Các bảng này đã được tạo đúng thiết kế, trước đây chưa liệt kê ở mục 16:

| Bảng | Khóa và ràng buộc chính | Dùng cho |
|---|---|---|
| `levels` | `id` PK; `order_index` UNIQUE | `LevelDto` (6.3) |
| `activities` | `id` PK; `UNIQUE(lesson_id, round_number)`; `round_number` 1–5 đi đúng cặp với `round_type` | 5 Round của một Lesson (D11) |
| `notification_settings` | `user_id` PK, FK → `users.id` ON DELETE CASCADE; `reminder_time` dạng `HH:mm`, mặc định `20:00`; hai công tắc mặc định `true` | 7.10 |
| `reminder_events` | `UNIQUE(user_id, kind, business_date)`; xóa user thì `user_id` về NULL | Mỗi user, mỗi loại nhắc, mỗi ngày tối đa một event (7.10). Nội bộ |
| `reminder_receipts` | PK `(event_id, device_id, generation)`; `attempt_count` 0–3 | Trạng thái gửi tới từng thiết bị (7.10). Nội bộ |
| `reminder_attempts` | `UNIQUE(event_id, device_id, generation, number)`; `number` 1–3 | Nhật ký từng lần gửi (7.10). Nội bộ |

`vocabularies` còn cột `difficulty` (text, nullable) mô tả độ khó của nội dung. Cột này không liên quan tới `difficulty` của FSRS trong `user_vocabulary_progress`.

### 16.1. Quyết định ERD (chốt)

| Câu hỏi | Quyết định | Lý do |
|---|---|---|
| `answers` là bảng riêng hay nằm trong `questions.payload`? | **Nằm hoàn toàn trong `questions.payload` (JSONB). Không có bảng/model `answers`.** | Đáp án luôn được đọc cùng câu hỏi; không có API nào CRUD đáp án riêng lẻ; 9 loại câu hỏi có shape khác nhau (cặp ghép, chuỗi token, danh sách text chấp nhận) nên bảng quan hệ không biểu diễn gọn |
| Có giữ `user_progress` không? | **Bỏ.** | Mọi số liệu cần cho API đều tính được từ bảng chi tiết (`GET /home`, `GET /progress`). Bảng tổng hợp = dữ liệu trùng lặp phải đồng bộ, dễ lệch giữa các thiết bị. Streak đã nằm ở `users.current_streak` / `last_learning_date` |
| Chuỗi quan hệ nội dung | `Level → Topic → Lesson → Activity → Question` | Kết thúc ở `Question` |
| Lưu câu trả lời của user? | Chỉ **quiz** (`quiz_answers`). **Round không lưu từng câu**, chỉ lưu kết quả ở `user_round_progress` (`best_score`, `stars`, `attempts`) | Round chỉ cần điểm tốt nhất; MVP không có màn xem lại từng câu |

> Nếu sau này cần thống kê nặng (ví dụ leaderboard), thêm **bảng cache/materialized view** có thể tái tạo từ bảng chi tiết — đó là P2, không đổi contract.

### 16.2. Cấu trúc `questions.payload` theo `type` (nội bộ — không phải API)

Các field bắt đầu bằng `correct*` / `accepted*` là **chỉ-server**: **không bao giờ** được serialize ra `GET` (dùng Pydantic schema output riêng cho client, mục 10.3).

| `type` | `payload` |
|---|---|
| `learn_card` | `{ "vocabularyId": "uuid" }` |
| `multiple_choice` | `{ "options": [{ "id", "text" }], "correctOptionId": "o3" }` |
| `picture_choice` | `{ "options": [{ "id", "imageUrl" }], "correctOptionId": "o2" }` |
| `sentence_correction` | `{ "options": [{ "id", "text" }], "correctOptionId": "o1" }` |
| `sentence_completion` | `{ "sentence": "She ___ to school.", "options": [{ "id", "text" }], "correctOptionId": "o2" }` |
| `matching` | `{ "left": [{ "id", "text"?, "imageUrl"? }], "right": [{ "id", "text"?, "imageUrl"? }], "correctPairs": [{ "leftId", "rightId" }] }` |
| `fill_blank` | `{ "sentence": "She ___ to school.", "wordBank": ["goes", "go"] \| null, "acceptedAnswers": ["goes"] }` |
| `translate` | `{ "sourceText": "Chào buổi sáng!", "direction": "vi_to_en", "tokens": [{"id":"t1","text":"Good"},{"id":"t2","text":"night!"},{"id":"t3","text":"morning!"}], "acceptedSequences": [["t1","t3"]], "acceptedAnswers": ["Good morning!"] }` |
| `sentence_order` | `{ "tokens": [{ "id", "text" }], "acceptedSequences": [["t3","t1","t2"]] }` |

Quy tắc schema nội bộ khi validate payload và seed:

- Choice: `correctOptionId` thuộc `options[].id` và các option ID duy nhất.
- Matching: hai cột không rỗng, ID duy nhất trong từng cột. Mỗi `leftId` có đúng một cặp trong `correctPairs`, các `rightId` đúng duy nhất, ID hai vế thuộc đúng cột. Sprint 6 yêu cầu `left.length = right.length`; chưa có distractor ở cột phải.
- Translate và Sentence order: `tokens` có ID duy nhất, `acceptedSequences` không rỗng. Mỗi chuỗi cũng phải không rỗng và chỉ chứa ID hợp lệ thuộc `tokens`, mỗi ID tối đa một lần. Translate cho phép token nhiễu nên một chuỗi chấp nhận có thể dùng tập con. Sentence order giữ quy tắc mỗi chuỗi chấp nhận dùng đúng tập token của câu.
- Fill blank và Translate: `acceptedAnswers` có ít nhất một phần tử và mỗi đáp án có nội dung sau chuẩn hóa (8.3). Fill blank yêu cầu `sentence` chứa `___` và `wordBank` có thể là `null`. Nếu `wordBank` là mảng, ít nhất một mục phải bằng một `acceptedAnswer` sau khi chuẩn hóa **cả hai** theo 8.3.

`prompt`, `explanation`, `imageUrl`, `audioUrl` là cột riêng của `questions` (không nằm trong `payload`). Mọi media trong DB, gồm cột của `questions`, `options[].imageUrl` và `matching.left/right[].imageUrl` trong `payload`, tuân đường dẫn tương đối `media/...` tại 2.3/D24; serializer tạo output URL tuyệt đối riêng, không sửa payload ORM hoặc ghi URL ngược vào DB.

---

### 16.3. Nghiệm thu Backend Sprint 5

- Seed idempotent: UUID cố định, không tạo trùng hoặc reset progress khi chạy lại; 5 Activity/Lesson; source/FK đúng; Vocabulary khớp Topic/Level; option ID duy nhất, đáp án thuộc options. Picture choice có ảnh thật trong `static/media` (URL ghép từ `MEDIA_BASE_URL` trả `200`; production HTTPS), không dùng URL giả. Seed validator (D23): mỗi Topic đúng 10 Vocabulary đủ `partOfSpeech` (≠ `other`)/`phonetic`/`meaning`/`audioUrl`; Round 1 = 10 `learn_card`; Round 2 = 5 `multiple_choice` + 5 `picture_choice`; mọi file media được tham chiếu đều tồn tại.
- Tách payload nội bộ và DTO client; GET không lộ đáp án/explanation ở mọi cấp, không sửa DB khi xáo; tập question/option ID giữ nguyên. Nghiệm thu đầy đủ 3 type Round 1–2; type khác nghiệm thu ở sprint tương ứng.
- Test C1: đổi qua lại; gọi lặp; request đồng thời; giữ SRS/ngày thêm; không gỡ từ đã ôn, kể cả bộ đếm về 0 sau `again`; cách ly user.
- Test check/submit/action không vượt khóa; Round 1 còn từ new ⇒ 409, toàn skipped ⇒ pass; Round rỗng không pass; Round 2 thiếu câu tính sai, trùng ID/ID ngoài Round/option ngoài câu/type sai ⇒ 422.
- Test điểm ở ngưỡng 70/80/100 bằng số nguyên và làm tròn xuống 1 chữ số. Test ghi tiến độ, streak và unlock Round 1–2 theo 7.5.1; check vẫn stateless.
- Test D22 với chỉ Round/Vocabulary progress; cách ly user; regression Level/Topic/Profile/Home và số query không N+1; Home dùng snapshot chung.
- Migration/seed được kiểm chứng trên PostgreSQL dev/test; fixture mở Round 2 tách khỏi seed nội dung. Fake repository test không thay thế integration test.

---

### 16.4. Nghiệm thu Backend Sprint 6

- Sau review contract, ổn định schema/DTO và validator, rồi triển khai scoring, GET và progress trước khi chạy seed chính thức. Có thể chuẩn bị nội dung và fixture nhỏ song song. Kiểm tra kiểu cột và CHECK constraint trên schema/Alembic thực tế trước khi quyết định có migration. Các field mới trong JSONB không tự kéo theo migration.
- Seed dự kiến mỗi Topic có Round 3 gồm 2 câu `matching` × 5 cặp (10 đơn vị), dùng Vocabulary của chính Topic. Round 4 gồm 3 `fill_blank`, 3 `translate`, 2 `sentence_order` (8 đơn vị). Dùng UUID ổn định (ví dụ `uuid5`), giữ idempotency và progress hiện có. Mở rộng và chạy kiểm tra D23 cùng schema payload trên bộ seed chính thức Round 1–4, trước khi ghi DB. Media tiếp tục theo D24.
- Kiểm tra `totalQuestions` trên GET Lesson, GET Round và submit nhất quán theo 9.1. Giữ mục tiêu không tăng số truy vấn của GET Lesson/GET Round so với baseline Sprint 5 và không N+1 khi tăng nội dung. Test baseline hiện có đo 12 query cho mỗi luồng GET Lesson và GET Round 1 tại tầng service, không tính auth. Đo lại trên fixture tương đương và xác định phương án truy vấn khi triển khai.
- Nghiệm thu C2/C7 và D13 bằng contract test theo `task.md`, gồm validation, tính điểm, không lộ cặp đúng, quyền truy cập, check stateless và rollback progress/unlock/streak. Nghiệm thu hồi quy Round 1–2 và xác minh seed trên PostgreSQL test.

### 16.5. Backend Sprint 8 — Đối chiếu và nghiệm thu

> Snapshot **trước triển khai Sprint 8** của S8-BE-01 (v1.4.0, 2026-11-27). Bảng hiện trạng dưới đây là bằng chứng lịch sử tại lần rà soát đó, không mô tả checkout hiện tại. Các yêu cầu nghiệm thu vẫn áp dụng; xem §16.6 cho rà soát mới sau Sprint 7–8.

**Trạng thái đối chiếu khi chốt v1.4.0**

| Phần | Bằng chứng trong checkout |
|---|---|
| Router và check | `backend/app/main.py` đã đăng ký `questions` và `rounds`. TestClient gọi app đang có với dependency auth/repository giả lập. Cả 6 route Sprint 8 trả `404 not-found`. Gọi check thật qua `RoundService.check_answer` với câu `source=vocabulary_quiz` trả `403 forbidden`. Sprint 8 cần đăng ký 6 route và bổ sung nhánh quyền Topic cho nguồn Quiz. |
| Quyền và bộ chấm | `topic_service.get_topic_state` / `get_topic_states_for_level` và `level_progress_provider` đã tính trạng thái theo user. `round_service.grade_question` đã chấm bốn dạng của Vocabulary Quiz, còn `round_content.question_dto` đã có mapper public và xáo options/tokens. Sprint 8 dùng lại logic phù hợp, bổ sung xáo `wordBank` ở GET Quiz khi có. `streak_service.touch()` hiện cập nhật đối tượng user, service gọi chịu trách nhiệm transaction. |
| Flashcard và Home | `RoundService.vocabulary_action` đã ghi ngày thêm, lịch đến hạn ngay cho lượt thêm mới và bảo vệ Undo bằng `last_reviewed`. Alembic `f2b8d6a30c95` và model `UserVocabularyProgress` đã có các cột SRS và ngày thêm. Sprint 8 dùng lại schema này cho C3/SRS. `home_service._home_placeholders` hiện trả `review_count = 0`, theo lộ trình Home Sprint 9. |
| Quiz và Alembic | Head của checkout là `a1c7e9d42b60`. Từ `c6e8a4b21d90` đã có `questions.topic_id → topics.id`, index theo Topic và CHECK cho `source=vocabulary_quiz` với `topic_id` bắt buộc, `activity_id`, `grammar_lesson_id` và `purpose` đều NULL. `users.id`, `topics.id`, `questions.id` đã sẵn sàng làm đích FK. Model/migration hiện chưa có `quiz_attempts`, `quiz_answers`, `grammar_lessons`. Head từ file migration và hành vi với fixture không xác nhận revision, dữ liệu legacy hoặc số câu seed trong DB đang chạy. |
| Android | `VocabularyApi` hiện có C1. `VocabularyDto`, `QuestionDto` và `QuestionResultDto` được dùng trong luồng Round. `QuestionApi` đã có check với body `{answer}`. DTO hiện có đủ bốn loại câu public và answer Translate theo token. Sprint 8 cần hỗ trợ serialize nhánh `text` của Translate theo §8.3. Các API Practice và DTO kho/ôn Flashcard, Vocabulary Quiz và Quiz result thuộc bước tích hợp tiếp theo. |

**Phối hợp migration theo §16**

- Sprint 8 tạo `quiz_attempts` và `quiz_answers` với các liên kết đã có đích. CHECK của Sprint 8 giới hạn `quiz_attempts.kind = vocabulary_quiz`, yêu cầu `topic_id` có giá trị và `grammar_lesson_id` NULL.
- Sprint 9 tạo `grammar_lessons`, thêm FK cho `quiz_attempts.grammar_lesson_id` và `questions.grammar_lesson_id` (cột trên questions hiện có, chưa có FK). Mở rộng CHECK của attempts để `grammar_quiz` yêu cầu `grammar_lesson_id` có giá trị và `topic_id` NULL. Sprint 8 không phụ thuộc bảng Grammar.
- Seed Sprint 8 sinh câu từ `vocabularies` của đúng Topic, dùng UUID ổn định, validate theo §16.2/D24, kiểm đủ kho O12 trước khi ghi và bảo đảm chạy lại không tạo câu trùng hay đổi ID mà lịch sử đã tham chiếu.

**Tiêu chí nghiệm thu sau triển khai**

| API | Tiêu chí |
|---|---|
| `GET /flashcards` | Kiểm tra DTO C3 và nullable, lọc Topic/search và loại từ đã Undo và từ của user khác. Test Topic từ hai Level có cùng `order_index`, trùng ngày, ngày NULL, mọi sort và ranh giới phân trang. |
| `GET /flashcards/review` | Chỉ lấy thẻ trong kho của user tại `next_review <= now`. Fixture trước/bằng/sau `now`, NULL, thẻ vừa thêm và thẻ người khác. Test thứ tự, trang rỗng và `total` trước phân trang. |

| `POST /flashcards/review` | 4 rating, làm tròn `.5`, sàn ease factor, ưu tiên `mastered`, UTC tại nửa đêm địa phương và chấm lặp cùng ngày. Test UUID/rating lỗi, 404 cho từ ngoài kho, rollback SRS và streak, chống mất cập nhật khi ghi đồng thời. Test `again` rồi C1 `skip` không xóa lịch sử. |
| `GET /vocabulary` | Lọc kết hợp và thứ tự ổn định. `status=new` gồm từ chưa có progress của user, kể cả khi user khác đã thêm từ đó vào kho. Test Topic khóa, không tồn tại, UUID lỗi, Level không có Topic mở và Topic/Level không khớp. |
| `GET /vocabulary/quiz` | `count` mặc định và cận 5/20, UUID/Topic lỗi, đúng Topic/source, ID riêng biệt, đáp ứng O12 và lỗi `count` khi kho thiếu. Kiểm tra allowlist đệ quy trên cả bốn loại, media D24 và xáo trộn giữ nguyên ID/payload. Hai lần GET có thể cho cùng kết quả do ngẫu nhiên. |
| `POST /vocabulary/quiz/submit` | Tự chấm, ngưỡng 70% và số thập phân theo §9.1, giữ thứ tự kết quả, không cấp sao/unlock. Nộp stateless hợp lệ kể cả khi không gọi check. Test 5/20 và ngoài khoảng, Topic khóa, ID trùng/ngoài kho/sai source, shape sai so với đáp án sai hợp lệ. Đối chiếu attempt, các answer và streak cùng user. Tiêm lỗi sau khi flush lịch sử hoặc cập nhật streak để xác minh rollback cả ba, không ghi dở. |
| `POST /questions/{questionId}/check` | Nguồn Quiz dùng cùng quyền Topic như GET. Topic khóa ⇒ `403 topic-locked`, câu không tồn tại ⇒ `404 not-found`, đáp án sai hợp lệ ⇒ `200` với `isCorrect=false`. Khi kiểm tra hồi quy Round, xác minh quyền Round và lỗi `round-locked`, Matching check một cặp, submit có `pairResults`, check không ghi lịch sử, attempts hoặc streak. |

- Với cả 6 API và check, test Bearer, envelope và mã lỗi hiện có. Đối chiếu `X-Request-Id` với `error.traceId`. Với ba GET có phân trang, `limit=101` ⇒ `422 validation-error`. Xác minh schema và transaction trên PostgreSQL test sau migration, rồi đối chiếu OpenAPI và parser Android theo §12.

---

### 16.6. S9-BE-01 — Rà soát mã nguồn trước Sprint 9 (2026-11-28)

**Phạm vi bằng chứng:** đọc working tree hiện tại, gồm các thay đổi Sprint 7 chưa commit và các file Progress/seed Sprint 7 chưa tracked; đọc `plan.md`, Sprint 7–9 trong `task.md`, model, migration, router, DI, service/repository và test liên quan. Không dùng checkbox hoặc báo cáo cũ làm bằng chứng thay code. **Không kết nối DB ứng dụng, không xác minh revision đã áp dụng, dữ liệu seed hay trạng thái server đang chạy.** Kết quả dưới đây là rà soát source; các test PostgreSQL được nhắc đến là test có trong repo, không phải kết quả đã chạy lại ở task này.

#### A. Ma trận hiện trạng và phụ thuộc Sprint 7–8

| Nhóm | Đã xác nhận trong code | Contract đã có nhưng còn thiếu/placeholder | Chưa thể kết luận từ source |
|---|---|---|---|
| Grammar | `Question` có source/purpose/owner Grammar (`backend/app/models/question.py:23`); public DTO, AnswerDto và validator payload có 4 dạng (§8; `backend/app/schemas/question.py:84`, `:189`; `backend/app/schemas/question_payload.py:175`); mapper public có thể tạo shape choice/completion (`backend/app/services/round_content.py:80`) | Không thấy model/table migration `GrammarLesson`, schema/service/repository/router Grammar hoặc đăng ký router trong `backend/app/main.py:26`. `RoundService.check_answer` chặn source Grammar bằng `403 forbidden` (`round_service.py:282`). `grade_question` chỉ đọc option từ MultipleChoice/PictureChoice và luôn dựng feedback multiple_choice cho TextChoice (`round_service.py:131`): chưa hỗ trợ đúng chấm/feedback sentence_correction/completion; không được coi có DTO là đã có runtime. Chưa bảo đảm explanation Grammar sai | Chưa có nghiệm thu 4 API, quyền Level, check Practice/Quiz, seed nội dung và submit Grammar. Code hiện tại chưa đáp ứng; không suy runtime từ schema |
| Quiz history | Model `QuizAttempt`/`QuizAnswer`, migration `b82c4d7a9e31`; submit Vocabulary lưu attempt/JSON AnswerDto, gọi touch và commit/rollback cùng transaction, khóa user (`backend/app/services/quiz_submission_service.py:42`). CHECK hiện chỉ cho vocabulary_quiz | `QuizResultDto` nhận literal grammar_quiz nhưng không có luồng ghi Grammar; Progress chưa đọc history, `recentQuizzes=[]` | Chưa xác minh DB đã có bảng/lịch sử hoặc seed Vocabulary Quiz; test hiện có: `backend/tests/test_db_quiz_history.py:75`, `test_db_vocabulary_quiz_submit.py` |
| Progress | `/progress` đã đăng ký (`backend/app/main.py:46`), router auth + DI (`backend/app/api/progress.py:18`). `ProgressService.get_progress` dùng snapshot chung, thống kê sao/Topic/Round thực tế (`backend/app/services/progress_service.py:26`) | Vocabulary 6 bộ đếm = 0, Grammar = 0/0/null, recentQuizzes=[] (`progress_service.py:58`). `VocabularyStatsDto` chưa có learned (`backend/app/schemas/progress.py:36`), cần cập nhật schema và service ở task code theo C6 | Không chạy lại API/DB của Progress; không khẳng định các số placeholder là thống kê thật. Bộ test có `backend/tests/test_db_progress_api.py:50` |
| Home / Profile | Home dùng Level snapshot, chọn Topic/Round thật, isNew từ Round progress (`backend/app/services/home_service.py:78`); Profile đọc effective streak thật (`backend/app/services/profile_service.py:26`) | Home `_home_placeholders` vẫn trả streak mặc định và totalStars/reviewCount/flashcardCount=0 (`home_service.py:34`). Profile totalStars, level.stars và level.progressPercent vẫn placeholder, maxStars dùng hằng số MVP (`profile_service.py:21`). Chưa đồng bộ 3 API đầy đủ | Không có đối chiếu live cùng user/now; Home.level thật không chứng minh Home.totalStars hoặc Profile đã thật |
| Level / Topic / Round progress | Provider D22 lọc user, UNION Round/Vocabulary, giữ fallback Topic (`backend/app/services/level_progress_provider.py:139`). Aggregate Round theo Topic dùng chung (`backend/app/repositories/topic_repository.py:67`, `:97`; `backend/app/services/topic_service.py:125`). Submit Round 1–5 giữ kỷ lục, hoàn thành Topic/mở Topic/Level, touch cùng transaction (`backend/app/services/round_service.py:328`, `:364`, `:406`) | Không thấy thiếu chuỗi xử lý chính trong code đã đọc. Giữ fallback sao Topic khi không có Round record và nguồn tồn tại tiến độ D22; không nhân đôi aggregate hoặc bỏ fallback trong Sprint 9 | Nghiệm thu Sprint 7 ghi ở task.md là kết quả lần trước, không chạy lại trong S9-BE-01; không xác minh dữ liệu cũ/chuỗi unlock trên DB ứng dụng |
| Flashcard / SRS | 3 route Flashcard đã nối (`backend/app/main.py:44`). Queue lọc user + is_in_flashcard + next_review<=cutoff (`backend/app/repositories/vocabulary_repository.py:103`); NULL bị loại khỏi queue nhưng kho vẫn có. C1 khởi tạo 0/0/2.5, due ngay (`backend/app/services/round_service.py:460`); thuật toán Decimal/ROUND_HALF_UP và lịch 00:00 VN đúng §9.4 (`backend/app/services/spaced_repetition_service.py:28`). Rating khóa user/thẻ, touch + commit/rollback (`backend/app/services/flashcard_service.py:74`) | Thẻ mới và nhiều rating/ngày **đã có quy định lẫn implementation**, không phải placeholder. Home/Progress chưa dùng các phép đếm này. Chính sách miền số/thời gian bất thường chưa rõ (O16) | Test DB có first review, same-day, rollback/concurrency (`backend/tests/test_db_flashcard_rating.py:42`, `:141`, `:172`, `:192`), nhưng không chạy lại PostgreSQL trong task này; không xác nhận lịch thật hoặc khả năng chịu tải |
| Streak | `today_vn`, `effective_streak`, `touch` ở `backend/app/services/streak_service.py:15`, `:39`, `:66`; Round, Vocabulary Quiz, rating Flashcard đã gọi touch; Profile/auth dùng giá trị hiệu chỉnh khi đọc | Home chưa nối đọc streak; Grammar submit chưa tồn tại. ProgressDto không có field streak, không mở rộng shape ngoài C6 | Không xác minh clock/DB/server thực tế. Số ngày trong response chỉ được coi đúng sau kiểm tra tích hợp theo mốc VN |

**Kết luận phụ thuộc:** Sprint 9 tái sử dụng provider/quyền Level, mapper public, chuẩn AnswerDto, scoring số nguyên, quiz history và SRS/streak của Sprint 7–8. Phải mở rộng bộ chấm choice theo đúng type Grammar và nhánh quyền check; không sao chép mặc định 5–20 câu hay source Topic của Vocabulary Quiz sang Grammar. Các file hiện có chưa commit vẫn là căn cứ source tại lần rà soát, không là bằng chứng đã merge/deploy.

#### B. Phụ thuộc database và bảo toàn Vocabulary Quiz

| Hạng mục | Bằng chứng model/migration hiện tại | Việc cần làm ở task migration Sprint 9 (chưa thực hiện) |
|---|---|---|
| `grammar_lessons` | Không tìm thấy model hoặc `create_table` trong `backend/app/models` / `backend/alembic/versions`; `backend/app/models/__init__.py` chưa đăng ký GrammarLesson | Tạo bảng trước khi thêm FK, map đúng Level và nội dung Markdown; schema chi tiết/seed theo task Sprint 9 |
| `questions.grammar_lesson_id` | **Đã có** UUID nullable và index, **chưa có FK**: model `backend/app/models/question.py:72`, migration `c6e8a4b21d90_create_activities_questions.py:74`. CHECK source-owner đã hỗ trợ Grammar + purpose khác NULL | Thêm FK vào cột hiện hữu, không tạo lại cột/bảng hoặc thay UUID câu. Kiểm tra owner Grammar mồ côi trước FK; không tự xóa/sửa dữ liệu để migration qua |
| `quiz_attempts.grammar_lesson_id` | **Đã có** UUID nullable, **chưa có FK**: model `backend/app/models/quiz.py:54`, migration `b82c4d7a9e31_create_quiz_history.py:28` | Thêm FK sau bảng Grammar, mở rộng CHECK cùng revision; giữ dữ liệu Vocabulary có cột này NULL |
| `ck_quiz_attempts_kind_owner_match` | `kind='vocabulary_quiz' AND topic_id IS NOT NULL AND grammar_lesson_id IS NULL` (`b82c4d7a9e31_create_quiz_history.py:41`) | Thay bằng OR hai nhánh: giữ nguyên nhánh Vocabulary; Grammar yêu cầu kind=grammar_quiz, grammar_lesson_id khác NULL, topic_id NULL. Không bỏ kiểm tra owner hoặc cho phép kind tùy ý |
| History và migration chain | Head trong **đồ thị file migration** là `b82c4d7a9e31`, sau `a1c7e9d42b60`; không phải `alembic current` của DB. QuizAnswer có FK, UNIQUE(attempt_id,question_id), answer JSONB object NOT NULL (`backend/app/models/quiz.py:65`) | Tạo revision ALTER tiếp theo, không sửa migration cũ hay tái tạo history. Giữ attempt/answer IDs, user/topic/question FK, điểm, thời gian, JSON answer và index hiện có. Chốt O15 trước lưu câu thiếu |

Nghiệm thu migration đề xuất trên PostgreSQL tạm có **history Vocabulary tồn tại trước upgrade**: đối chiếu đầy đủ hàng/ID/giá trị trước-sau, ghi được cả hai kind, chặn owner sai và FK mồ côi, kiểm cách ly user và source câu. Downgrade phải từ chối khi có dữ liệu Grammar không thể biểu diễn ở schema Sprint 8; không tự xóa attempt/câu/bài để hạ cấp. Không chạy migration, seed hoặc thay dữ liệu trong S9-BE-01.

#### C. Quyết định còn mở và thứ tự triển khai đề xuất

- O13: chốt phạm vi/mẫu số thống kê Grammar trước code aggregate; không dùng các số ví dụ làm đặc tả.
- O14: chốt manifest/số câu/thứ tự seed và phản hồi bộ rỗng. Số câu cố định theo bài/purpose đã chốt D21; giá trị cụ thể chưa chốt.
- O15: chốt nộp trắng và biểu diễn history câu thiếu trước submit; không đổi `answer` nullable hoặc bịa AnswerDto trong task tài liệu.
- O16: chính sách SRS vượt miền lưu trữ/clock bất thường; không thay công thức đã chốt. Với trạng thái thẻ mới hợp lệ, `again`/`hard`/`good`/`easy` đều cho interval đầu 1 ngày; `good`/`easy` tăng repetition. Rating lặp cùng ngày luôn lấy trạng thái sau lần ghi trước, streak chỉ tính một ngày (§9.4).

**Đề xuất S9-BE-02:** chỉ nền tảng lưu trữ Grammar: model `GrammarLesson` và đăng ký metadata, một migration kế tiếp tạo bảng + thêm hai FK hiện thiếu + mở rộng owner CHECK, giữ nguyên history Vocabulary. Test PostgreSQL về constraint, dữ liệu tồn tại, round-trip migration/downgrade có guard. Chưa triển khai seed, API/service/scoring/Progress/Home/Profile/SRS hoặc Android; các phần đó ở task kế tiếp sau review contract và các quyết định tương ứng. Không suy việc hoàn thành S9-BE-01 là cho phép chạy migration DB ứng dụng.

#### D. Kiểm tra S9-BE-01

- Trong `backend`, với `ELA_RUN_DB_TESTS=0`: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_service_spaced_repetition.py tests/test_service_streak.py tests/test_flashcard_review_api.py` ⇒ **40 passed, 1 warning**. Warning Starlette TestClient/httpx deprecation; không đổi dependency. Test hàng đợi dùng SQLite tạm; không chứng minh PostgreSQL/FK/transaction hoặc DB ứng dụng.
- Python `json.loads` parse **58/58** fenced JSON của contract. Đối chiếu field ví dụ Home/Progress với AST của DTO hiện có: khớp, ngoại trừ **learned là field C6 mới chờ task code**, đã ghi rõ trong ma trận. DTO Grammar chuyên biệt chưa tồn tại nên chỉ đối chiếu shape contract và union Question/Answer có sẵn.
- Đã đọc diff của từng tài liệu so với bản chụp trước sửa, tìm lại learned/Grammar/Home/Progress, kiểm bảng Markdown và tham chiếu file/dòng; sửa ghi chú C5/C6 cũ thành lịch sử để không mâu thuẫn trạng thái mới.
- `git diff --check` theo cấu hình hiện tại và `git diff --no-index --check` cho **cả hai tài liệu bị ignore** không có lỗi whitespace; no-index trả exit 1 vì có khác biệt nội dung. Có cảnh báo Git LF→CRLF; một lượt chẩn đoán tắt autocrlf báo CR cuối dòng ở source sẵn có, kiểm lại với `core.whitespace=trailing-space,space-before-tab,cr-at-eol` trả exit 0. Bytes tài liệu vẫn UTF-8/LF như trước. Đối chiếu SHA-256 xác nhận **400 file Python/Kotlin/XML** trong backend app/migration/test và Android source giữ nguyên. Không stage/commit/push hoặc sửa ignore.
- Không chạy toàn bộ suite, PostgreSQL, migration/seed, server live hay Android build; chưa nghiệm thu triển khai Sprint 9. `api-contract.md` và `task.md` là file local bị `.gitignore` hiện có loại khỏi diff Git thông thường, cần lưu ý khi bàn giao/review contract.

### 16.7. Lưu trữ FSRS (đã triển khai ở FSRS-BE-03)

Migration `e7b31f5c9a48` đã tạo toàn bộ cột, bảng và ràng buộc dưới đây. Từ FSRS-BE-04, mỗi lượt chấm thành công ghi hai cột S/D và đúng một dòng `review_logs`.

**`user_vocabulary_progress` thêm hai cột**

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `stability` | `double precision`, nullable | `0.001 ≤ S ≤ 36500` |
| `difficulty` | `double precision`, nullable | `1 ≤ D ≤ 10` |

- Hai cột cùng NULL hoặc cùng có giá trị, không có default. CHECK phải loại NaN và ±vô cực; trong PostgreSQL, NaN lớn hơn mọi số nên cận trên đã loại NaN, vẫn cần test riêng.
- Migration để NULL cho mọi dòng cũ, không quy đổi hàng loạt, không sửa `next_review` (F6). Undo C1 chỉ áp dụng cho thẻ chưa ôn nên hai cột vốn đã NULL ở luồng đó; các nhánh đưa SRS về mặc định vẫn đặt lại cả hai về NULL.

**`review_logs`**, mỗi lượt chấm thành công một dòng

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | UUID PK | |
| `user_id` | UUID NOT NULL, FK → `users.id` ON DELETE CASCADE | |
| `vocabulary_id` | UUID NOT NULL, FK → `vocabularies.id` ON DELETE RESTRICT | |
| `rating` | smallint NOT NULL | 1–4 = `again`/`hard`/`good`/`easy` |
| `reviewed_at` | timestamptz NOT NULL, không có default | Cùng giá trị với `last_reviewed` của lượt đó; service truyền mốc `now` lấy sau khi khóa thẻ |
| `elapsed_days` | integer, nullable | Ngày lịch Việt Nam, ≥ 0; NULL ở lần ôn đầu |
| `stability_before`, `difficulty_before` | double precision, nullable | `fsrs`: trạng thái dùng để tính, NULL ở lần ôn đầu; thẻ vừa quy đổi từ SM-2 ghi giá trị quy đổi. `sm2`: S, D đang lưu trên thẻ trước khi bị xóa (G2), hoặc NULL |
| `predicted_r` | double precision, nullable | R **trước** khi cập nhật bằng đánh giá mới; NULL ở lần ôn đầu và khi chạy `sm2` |
| `stability_after`, `difficulty_after` | double precision, nullable | NULL khi chạy `sm2` |
| `interval_after` | integer NOT NULL | ≥ 0; `0` với `again` dưới FSRS |
| `algorithm` | varchar(16) NOT NULL | `fsrs` hoặc `sm2` |
| `params_version` | varchar(64), nullable | `fsrs6-default`; bắt buộc khi `fsrs`, NULL khi chạy `sm2` |

**Ràng buộc CHECK**

Cặp S/D áp cho cặp hiện tại của `user_vocabulary_progress` và hai cặp `before`, `after` của `review_logs`:

```sql
(s IS NULL AND d IS NULL)
OR (s IS NOT NULL AND d IS NOT NULL
    AND s BETWEEN 0.001 AND 36500
    AND d BETWEEN 1 AND 10)
```

Không được bỏ hai điều kiện `IS NOT NULL`: PostgreSQL coi CHECK cho kết quả NULL là đạt, nên thiếu chúng vẫn lưu được S mà không có D.

Riêng `review_logs`:

```sql
rating BETWEEN 1 AND 4
elapsed_days >= 0
interval_after >= 0
predicted_r > 0 AND predicted_r <= 1

predicted_r IS NULL
OR (elapsed_days IS NOT NULL AND stability_before IS NOT NULL)

(algorithm = 'fsrs' AND stability_after IS NOT NULL AND params_version IS NOT NULL)
OR (algorithm = 'sm2' AND stability_after IS NULL
    AND predicted_r IS NULL AND params_version IS NULL)
```

- Index duy nhất ngoài khóa chính: (`user_id`, `vocabulary_id`, `reviewed_at`).
- Bảng chỉ thêm: ứng dụng không sửa hoặc xóa từng dòng. Downgrade migration phải từ chối khi còn log hoặc còn thẻ có S/D.
- Ghi cùng transaction với SRS và streak. Không backfill lịch sử trước khi có bảng.
- Ánh xạ API `history[]` (§7.7): `reviewed_at` → `reviewedAt`, `rating` → `rating`, `elapsed_days` → `elapsedDays`, `predicted_r` → `predictedRetrievability`, `interval_after` → `intervalDays`.

---

## Changelog

| Phiên bản | Ngày | Thay đổi | Người duyệt |
|---|---|---|---|
| 1.8.0 | 2026-12-27 | **S11-BE-07:** `POST /auth/register` và `POST /auth/login` trả `429 rate-limited` kèm `Retry-After` khi vượt giới hạn (§7.2); cập nhật D17, O8 và dòng 429 ở §3.3. Không đổi endpoint, field, migration hay danh mục `error.type`; Android đã xử lý sẵn. | User yêu cầu ở S11-BE-07. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.6 | 2026-12-27 | **FSRS-AND-06 (chỉ tài liệu):** §11.5 mô tả cách Android kiểm tra `lastReviewedAt` của thẻ khi kết quả chấm chưa rõ. Giữ nguyên endpoint, field, schema, thuật toán và `error.type`. | User yêu cầu ở FSRS-AND-06. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.5 | 2026-12-26 | **Sao tạm và nội dung Vocabulary Quiz:** §9.1 cho phép Android hiển thị sao tạm trong lượt đang làm, tính từ kết quả `check` của server; kết quả submit vẫn là cuối cùng. §8.2 quy ước `prompt` của Vocabulary Quiz chỉ chứa nội dung, `fill_blank` chứa bản dịch tiếng Việt của cả câu; cập nhật ví dụ §7.6. Không đổi endpoint, field, kiểu dữ liệu, cách chấm, migration hay `error.type`. | User chốt phương án sao tạm ngày 2026-12-26. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.4 | 2026-12-25 | **FSRS-AND-03 (chỉ tài liệu):** sửa câu về ngôn ngữ ở §11.5 vì màn ôn và kho từ Flashcard đã có tiếng Việt. Không đổi endpoint, field, công thức hay `error.type`. | User yêu cầu ở FSRS-AND-03. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.3 | 2026-12-25 | **FSRS-BE-08 (chỉ tài liệu):** đối chiếu mục 16 với database dev. Thêm `users.auth_version`; sửa lý do của `users.password_changed_at` cho khớp §4.1; ghi đúng cách bảo đảm duy nhất của `device_tokens` và `user_round_progress`; liệt kê sáu bảng đã có mà mục 16 chưa nêu. Ghi rõ backend FSRS không còn phần 🚧. Không đổi endpoint, field, công thức, migration hay `error.type`. | User yêu cầu bổ sung `auth_version` và đối chiếu mục 16 ở FSRS-BE-08. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.2 | 2026-12-24 | **FSRS-EV-01 (chỉ tài liệu):** bổ sung bằng chứng trên dữ liệu Anki thật cho F8 (§1.3), quyết định giữ nguyên. Không đổi endpoint, field, công thức, tham số mặc định, migration hay `error.type`. | User yêu cầu bổ sung bằng chứng cho F8 ở FSRS-EV-01. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.1 | 2026-12-24 | **FSRS-BE-07 (chỉ tài liệu):** giữ nguyên quyết định F8, ghi rõ lý do và nơi đặt bộ tối ưu offline (§1.3). Không đổi endpoint, field, công thức, migration hay `error.type`. | User yêu cầu sửa lý do F8 ở FSRS-BE-07. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.7.0 | 2026-12-24 | **FSRS-BE-06 (non-breaking):** thêm `intervalDays` vào `FlashcardLibraryItemDto` (I1). Triển khai `POST /flashcards/memory/simulate` thiết kế từ v1.6.0. **Đổi trước khi có client dùng:** H2 nhận biết từ vừa Quên bằng `interval = 0` khi thẻ đã có S, D, nên từ vừa bấm Khó không còn là `forgetting`; `easeFactor`, `intervalDays`, `nextReviewDay` của SM-2 trong mô phỏng thành nullable (I2). Ghi rõ mã lỗi từng field của request mô phỏng, cách tính điểm bằng số nguyên, ba kịch bản có sẵn và cách hiển thị ở §11.5. Không đổi migration, công thức, luồng ghi hay `error.type`. | User chốt H2 mới, I1, I2 ở FSRS-BE-06. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.6.3 | 2026-12-23 | **FSRS-BE-05 (field và endpoint đã thiết kế từ v1.6.0, non-breaking):** triển khai `retrievability`, `memoryLevel`, `intervalPreview`, `memory` và `GET /flashcards/{vocabularyId}/memory`; bỏ 🚧 ở các phần này. Thêm H1–H3 (§1.3). **Đổi quy tắc trước khi có client dùng:** `memoryLevel` xét trên R đã làm tròn (H1); nhận biết từ vừa Quên bằng `repetition_count = 0` thay cho `interval = 0` (H2, hệ quả với `hard` ở §9.4.5). Làm rõ field `null` khi dữ liệu thẻ không nhất quán (H3), history chỉ lấy log không mới hơn thẻ, `404` cho từ đã gỡ, và hai trạng thái còn thiếu trong bảng §7.7. Không đổi field cũ hay `error.type`. | User chốt H1–H3 ở FSRS-BE-05. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.6.2 | 2026-12-23 | **FSRS-BE-04 (không đổi endpoint, field, kiểu hay `error.type`):** FSRS-6 chạy trong `POST /flashcards/review`, cờ `SRS_ALGORITHM`, ghi `review_logs`; bỏ 🚧 ở các phần này. Thêm G1–G4 (§1.3); §9.4.4 thứ tự xét `status`, `again` luôn `learning`; §9.4.7 và §16.7 làm rõ S/D trước trong log khi chạy `sm2`. Chuyển `memory`, `memoryLevel` của `POST /flashcards/review` từ FSRS-BE-04 sang FSRS-BE-05. | User chốt G1–G4 ở FSRS-BE-04. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.6.1 | 2026-12-23 | **FSRS-BE-03 (làm rõ storage, không đổi API):** §16.7 ghi đủ biểu thức CHECK (cặp S/D cho cả `before`/`after`, miền `predicted_r`, `predicted_r` cần trạng thái trước, tính nhất quán theo `algorithm`), độ dài `algorithm`/`params_version`, `reviewed_at` không có default, điều kiện từ chối downgrade. Không đổi cột, kiểu, FK, endpoint, field hay `error.type`. | User chốt thiết kế ở FSRS-BE-03. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.6.0 | 2026-12-22 | **FSRS-01 (chỉ tài liệu, non-breaking):** chốt F1–F10 (§1.3), thay SM-2 rút gọn bằng FSRS-6 trong §9.4, giữ SM-2 ở §9.4.8 cho `SRS_ALGORITHM=sm2`. Thêm field `retrievability`, `memoryLevel`, `intervalPreview` (C8 lên P0), `memory`; thêm `GET /flashcards/{vocabularyId}/memory` và `POST /flashcards/memory/simulate`; enum `MemoryLevel`; hợp đồng Android §11.5; thiết kế lưu trữ §16.7. Khi bật FSRS, `again` đổi từ ôn lại ngày mai sang **ôn lại hôm nay**. Chưa có phần API/DB nào được triển khai, xem 🚧. Không đổi tên, xóa hoặc đổi kiểu field cũ; không đổi `error.type`. | User chốt nội dung F1–F10. *Chờ Backend Dev + Android Dev review theo §12; chưa merge* |
| 1.5.4 | 2026-12-06 | **S10-BE-13:** review toàn văn/chốt nội dung Sprint 10 theo User; đóng G01: GET /health canonical root, ngoại lệ /api/v1, không alias. Làm rõ health 200/503 và HealthDto, D5/§14 không áp null lên DTO có object; reset tăng auth_version cùng hash/audit theo cơ chế đã có. Giữ N01–N12, O13–O16, SRS/grading/unlock/history/streak/public business DTO. Receipt phân biệt review/source-test/runtime; không reset lịch sử. | User ủy quyền chốt nội dung; Codex review kỹ thuật. Không giả teammate approval hoặc Git merge |
| 1.5.3 | 2026-12-05 | **S10-BE-10 P0.** Làm rõ private claim av và users.auth_version để vô hiệu JWT độc lập precision thời gian. Token legacy thiếu claim phải đăng nhập lại. Giữ public AuthResultDto/status/error/expiry và rule reset-password. Chi tiết source/test, migration và giới hạn tại kế hoạch Sprint 10 §17. | *Chờ Backend Dev + Android Dev review theo §12; chưa review/merge* |
| 1.5.2 | 2026-12-04 | **S10-BE-01, chỉ tài liệu:** đồng bộ change-password P0 theo plan Sprint 10; giữ 200 AuthResultDto/token mới, token cũ vô hiệu và 400 wrong-password. Dẫn lại quy tắc kiểu dữ liệu settings ở §2.3, ghi ranh giới OPEN của dispatch và liên kết audit/kế hoạch Sprint 10. Không đổi endpoint/field/error enum, O13–O16 hoặc logic Sprint 9; không xác nhận implementation/DB/runtime. | *Chờ Backend Dev + Android Dev review theo §12; chưa review/merge* |
| 1.5.1 | 2026-11-29 | Round 4: clarify authored Vietnamese prompt for fill_blank/sentence_order and optional D24 illustrations. No API shape or grading changes. | Pending review under section 12 |
| 1.5.0 | 2026-11-28 | **S9-BE-01 (tài liệu):** bổ sung C6 learned (gồm skipped), giữ các bộ đếm; làm rõ Grammar theo bài/purpose, quyền Level/check/submit/explanation và AnswerDto; đồng bộ định nghĩa sao, đến hạn, kho Flashcard, isNew và nullable; thêm ma trận source Sprint 7–9, phụ thuộc FK/CHECK bảo toàn quiz history và O13–O16 chưa chốt. §16.5 được đánh dấu snapshot lịch sử. Không sửa code/DB, chưa triển khai Sprint 9 | *Chờ Backend Dev + Android Dev review theo §12* |
| 1.4.0 | 2026-11-27 | **S8-BE-01:** thêm C3 (`GET /flashcards`), chốt hợp đồng 6 API Flashcard/Vocabulary, quyền Topic cho check Vocabulary Quiz, O6/O12, làm tròn SRS và yêu cầu migration lịch sử Quiz. Cập nhật lộ trình, ví dụ và tiêu chí nghiệm thu §16.5. | *Chờ Backend Dev + Android Dev review theo §12* |
| 1.3.0 | 2026-11-23 | **Sprint 6 (contract-first):** C2 tách shape Matching check/submit, tính lần thử đầu theo `leftId`. C7 thêm `pairResults` và hai field feedback trả null cho Matching. D13 mở rộng Translate sang text, giữ phương án token. Áp dụng số đơn vị chấm cho GET Lesson/Round và submit, mở rộng progress Round 1–2 cho Round 3–4. Đây là thay đổi shape đã mô tả cho Matching so với v1.2.5, trước khi luồng chấm Matching được triển khai. Round 1–2, endpoint, mã lỗi và ngưỡng điểm giữ nguyên | *Chờ Backend Dev + Android Dev review* |
| 1.2.5 | 2026-11-17 | Làm rõ **D24/2.3/16.2**: đường dẫn DB `media/...` tương đối với static root `app/static`, base URL kết thúc `/`, ví dụ file–DB–base–response; áp dụng cả media payload picture choice/matching, giữ null và không sửa payload ORM khi serialize. Không đổi endpoint, enum, O12, SRS hoặc số lượng nội dung D23. Chỉ chốt quy ước, chưa triển khai media serving | *Chờ Backend Dev + Android Dev review* |
| 1.2.4 | 2026-11-17 | **Nội dung học & media (Sprint 5):** thêm **D23** (mỗi Topic 10 Vocabulary; Round 1 = 10 `learn_card`; Round 2 = 5 `multiple_choice` + 5 `picture_choice`; Vocabulary bắt buộc có từ loại/phiên âm/nghĩa tiếng Việt/âm thanh) và **D24** (media trong static backend, DB lưu đường dẫn tương đối, `MEDIA_BASE_URL`); `VocabularyDto.phonetic` và `audioUrl` từ nullable ⇒ **non-null** (6.7); nới quy tắc URL media cho dev (2.3); cập nhật ERD/seed/nghiệm thu (16, 16.2, 16.3); ghi chú Round = `activities` (D11); thêm O12. Không đổi endpoint. Thắt chặt `VocabularyDto` — cần xác nhận chưa có code/migration/seed dựa trên field nullable | *Chờ Backend Dev + Android Dev review* |
| 1.2.3 | 2026-11-13 | **Sprint 5:** C1 và ngày thêm; kết quả submit tạm Sprint 5–6; validation Round 1–2/Round rỗng; không lộ đáp án; D22 và Home Round thật; seed và nghiệm thu. C2/C3/C6/C7 chưa triển khai. | Theo yêu cầu Project Leader; chờ hai Dev review trước merge |
| 1.2.2 | 2026-11-09 | **BE-FP:** thêm 3 endpoint public quên mật khẩu bằng OTP qua email (`POST /auth/forgot-password`, `POST /auth/forgot-password/verify-otp`, `POST /auth/reset-password`, mục 4.3, 5, 7.2); thêm `invalid_otp` và `invalid_reset_token` vào bảng 3.3; thêm bảng `password_reset_requests` vào mục 16; ghi chú không trả 429 ở luồng này để chống dò tài khoản và CAPTCHA chỉ ở client | *Chờ Project Leader duyệt* |
| 1.2.1 | 2026-10-25 | **C4:** thêm `TopicDto.themeKey` (6.4) và cột `topics.theme_key` (mục 16); làm rõ khóa chính và miền giá trị của `user_topic_progress` (mục 16). Không đổi endpoint. *(Các thay đổi C1–C3, C5–C7 trong `task.md` vẫn chờ PR theo sprint dùng.)* | *Chờ Project Leader duyệt* |
| 1.2.0 | 2026-10-11 | Đóng các lỗ hổng từ review: **D21** mẫu số chấm điểm (Round/Grammar quiz bộ câu cố định; Vocabulary Quiz `answers.length` 5–20, ID thuộc kho, không trùng ⇒ 422); **D22** Level đã có tiến độ không bị khóa lại (9.2); `X-Request-Id` có trên mọi lỗi kể cả 500 + validate định dạng; thêm `405 method-not-allowed`, `413 payload-too-large`; `sort` sai ⇒ 422 (không còn 400); `_CODE_MAP` đầy đủ; `PUT /profile` + `encodeDefaults`; sửa ví dụ SRS (6.8, 7.7) và chuẩn hóa 9.4; đặt tên DTO còn thiếu (6.11); ghi rủi ro `check` (4.4); `change-password` trả token mới + `users.password_changed_at` (P1, chưa implement). Open items O9–O11. **Đổi hành vi so với 1.1.x** ở: quiz `submit`, `sort` sai, `change-password` — cần xác nhận chưa có code nào dựa vào | _(chờ Backend Dev + Android Dev review)_ |
| 1.1.1 | 2026-10-04 | Làm rõ ERD: **không có bảng `answers`** (đáp án trong `questions.payload`, thêm 16.1–16.2, D19); **bỏ `user_progress`** (D20); làm rõ kiểu trả lời của từng `type` ở 8.2. Không đổi API | Project Leader |
| 1.1.0 | 2026-10-04 | Đối chiếu `task.md`: đăng nhập bằng `identifier`; bỏ refresh token (access 7 ngày); mô hình chấm stateless (`rounds/{id}/submit`, `questions/{id}/check`) thay Attempt Engine; endpoint theo task.md (30 endpoint, 5 bổ sung); bỏ `X-Device-Id`, `users.timezone` (cố định `Asia/Ho_Chi_Minh`). **Breaking so với 1.0.0** nhưng chưa có code nào dựa trên 1.0.0 | Project Leader |
| 1.0.0 | 2026-10-04 | Bản nháp đầu chỉ dựa trên `plan.md` (34 endpoint) — **đã bị thay thế** | Project Leader |
