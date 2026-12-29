# JSON mẫu của API FSRS

Dành cho người làm FSRS-AND-01 đến FSRS-AND-05. Dùng làm response của MockWebServer và để test DTO.

Mỗi file là một response đầy đủ, gồm cả envelope, lấy từ server thật ngày 2026-12-24 (contract v1.7.0, FSRS-BE-06). ID đã thay bằng UUID giả; cùng một ID là cùng một từ trong mọi file. Host media đã thay bằng `https://owla.example/static/`, nên link ảnh và âm thanh không mở được. Không có thông tin cá nhân. `curve` và `points` giữ đủ mọi điểm.

| File | Endpoint | Nội dung cần chú ý |
|---|---|---|
| `review-queue.json` | `GET /flashcards/review` | 6 thẻ: hai thẻ mới (`retrievability: null`, preview 0/1/2/8), ba thẻ đã ôn, một thẻ vừa bấm Quên (`baby`, `intervalDays: 0`) |
| `library-four-levels.json` | `GET /flashcards` | Đủ bốn mức nhớ. `baby` là `forgetting` với `intervalDays: 0`: hiện "Cần ôn lại hôm nay". `family` là `forgetting` với `intervalDays: 2`: hiện "Sắp quên" |
| `review-good.json` | `POST /flashcards/review` | Chấm `good` |
| `review-again.json` | `POST /flashcards/review` | Chấm `again`: R = 1,0 nhưng `memoryLevel` là `forgetting`, `nextReviewAt` ở quá khứ |
| `review-sm2.json` | `POST /flashcards/review` | Server chạy `SRS_ALGORITHM=sm2`: `memory` và `memoryLevel` là `null` |
| `memory-reviewed.json` | `GET /flashcards/{vocabularyId}/memory` | Đã ôn hai lần, 23 điểm đường cong. Lượt đầu trong `history` có hai field `null` |
| `memory-not-reviewed.json` | `GET /flashcards/{vocabularyId}/memory` | Chưa ôn: `memory: null`, `curve` và `history` rỗng |
| `memory-just-forgotten.json` | `GET /flashcards/{vocabularyId}/memory` | Vừa bấm Quên, 15 điểm đường cong |
| `simulate-steady.json` | `POST /flashcards/memory/simulate` | Kịch bản "Nhớ tốt" |
| `simulate-forgetful.json` | `POST /flashcards/memory/simulate` | Kịch bản "Hay quên", ngày 0 và ngày 3 đều có hai lượt ôn |
| `simulate-absent-30-days.json` | `POST /flashcards/memory/simulate` | Kịch bản "Bỏ học 30 ngày" |
| `simulate-sm2-out-of-range.json` | `POST /flashcards/memory/simulate` | 20 lượt `easy` cùng ngày: ba field SM-2 là `null` từ lượt thứ 11, hiện "Vượt quá phạm vi" |

Request của bốn file mô phỏng đều có `targetRetention: 0.9`:

| File | `reviews` (`day` `rating`) |
|---|---|
| `simulate-steady.json` | 0 good, 2 good, 13 good, 59 good |
| `simulate-forgetful.json` | 0 again, 0 good, 1 good, 3 again, 3 good, 5 good |
| `simulate-absent-30-days.json` | 0 good, 2 good, 43 good |
| `simulate-sm2-out-of-range.json` | 0 easy, lặp 20 lần |

Ngày giờ trong file là cố định, nên test có so với "hôm nay" phải dùng đồng hồ giả đặt vào 2026-12-24.

Các file này không tự cập nhật khi API đổi. Nếu khác contract thì contract đúng.
