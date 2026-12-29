# Vận hành FSRS trên backend

Dành cho người chưa làm phần FSRS. FSRS là thuật toán quyết định **bao lâu nữa cho bé ôn lại một từ**. Mỗi từ của mỗi người có hai con số: độ bền trí nhớ (`stability`, tính bằng ngày) và độ khó (`difficulty`, 1–10). Thuật toán cũ là SM-2, vẫn giữ trong code để quay lại khi cần.

Mọi lệnh chạy bằng PowerShell trong thư mục `backend/`. Quy tắc chi tiết: [`api-contract.md`](../api/api-contract.md) mục 9.4 và 16.7.

## 1. Cập nhật trên máy khác

Làm đúng thứ tự:

1. Dừng server.
2. Sao lưu database (mục 3).
3. Lấy code mới. Cài lại thư viện nếu `requirements.txt` đổi.
4. Cập nhật database:

   ```powershell
   .venv\Scripts\python.exe -m alembic upgrade e7b31f5c9a48
   .venv\Scripts\python.exe -m alembic current
   ```

   Lệnh thứ hai phải in `e7b31f5c9a48`. Bước này chỉ thêm cột và bảng, không sửa lịch ôn đang có.
5. Khởi động lại server: `.venv\Scripts\python.exe -m uvicorn app.main:app --timeout-keep-alive 75`.
6. Mở kho Flashcard bằng tài khoản đã có từ. `/health` trả 200 **chưa** đủ, xem ngay dưới đây.

**Nếu quên bước 4:** server vẫn khởi động, `/health`, Home và Progress vẫn chạy, nhưng Flashcard trả `500 internal-error` với mọi người đã có từ trong kho. Kho trống vẫn trả 200, nên đừng thử bằng tài khoản mới. Log server có `UndefinedColumn: column user_vocabulary_progress.stability does not exist`. Chạy bước 4 rồi khởi động lại là hết, không mất dữ liệu.

## 2. Đổi giữa FSRS và SM-2

Đặt trong `backend/.env`, rồi **khởi động lại server** (server chỉ đọc giá trị này lúc khởi động):

```text
SRS_ALGORITHM=fsrs
```

Chỉ nhận `fsrs` hoặc `sm2`, chữ thường. Không đặt thì dùng `fsrs`. Giá trị khác làm server dừng ngay với thông báo `SRS_ALGORITHM Input should be 'fsrs' or 'sm2'`.

**Nên đổi sang `sm2` khi** việc chấm thẻ trả 500 hàng loạt sau khi đã loại trừ lỗi migration, hoặc lịch ôn FSRS sai rõ ràng cho nhiều người. **Không cần đổi khi** chỉ một thẻ lỗi, hoặc chỉ muốn lịch dày hay thưa hơn.

| | `fsrs` | `sm2` |
|---|---|---|
| Bấm Quên | Ôn lại ngay hôm nay | Ôn lại ngày mai |
| Mức nhớ, đường cong quên | Có | `null`, app phải ẩn đi |
| Khi chấm thẻ | Lưu `stability`, `difficulty` | Đặt hai cột này về trống |

Đổi qua lại không cần sửa dữ liệu. Thẻ chưa chấm giữ nguyên lịch. Khi trở lại `fsrs`, thẻ đã chấm bằng SM-2 được quy đổi ở lần chấm kế tiếp. Quy đổi chỉ là ước lượng, nên đổi qua lại nhiều lần làm mất dần độ chính xác.

## 3. Sao lưu và khôi phục

Sao lưu ra file trên máy. Không dùng dấu `>` của PowerShell vì nó làm hỏng file nhị phân:

```powershell
docker exec english_learning_app_db sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/owla.dump'
docker cp english_learning_app_db:/tmp/owla.dump backups\owla.dump
docker exec english_learning_app_db rm /tmp/owla.dump
```

File này chứa email và mật khẩu đã băm của người dùng: để trong `backend/backups/` (Git bỏ qua thư mục này), không gửi qua chat.

Khôi phục vào một database **mới** để không ghi đè dữ liệu đang có:

```powershell
docker cp backups\owla.dump english_learning_app_db:/tmp/owla.dump
docker exec english_learning_app_db sh -c 'createdb -U $POSTGRES_USER owla_restore'
docker exec english_learning_app_db sh -c 'pg_restore -U $POSTGRES_USER -d owla_restore --exit-on-error /tmp/owla.dump'
```

Kiểm tra xong thì đổi tên database trong `DATABASE_URL` thành `owla_restore` và khởi động lại server. Database cũ còn nguyên để đối chiếu.

**Vì sao `alembic downgrade` bị từ chối:** hạ xuống bản trước FSRS sẽ xóa bảng `review_logs` và hai cột trí nhớ. Lịch sử ôn không tính lại được từ đâu khác, nên khi đã có một dòng log hoặc một thẻ có `stability`, lệnh dừng với `Refusing FSRS downgrade` và không đổi gì. Muốn bỏ FSRS thì dùng `SRS_ALGORITHM=sm2`, không cần downgrade.

## 4. Thấy hiện tượng này thì kiểm chỗ này

| Hiện tượng | Kiểm |
|---|---|
| Flashcard trả 500, Home vẫn chạy | `alembic current`. Khác `e7b31f5c9a48` là quên migration (mục 1) |
| Server không khởi động, log nhắc `SRS_ALGORITHM` | Giá trị cờ trong `.env` hoặc biến môi trường (mục 2) |
| Đổi cờ mà không thấy khác | Đã khởi động lại chưa. Biến môi trường được ưu tiên hơn `.env` |
| Mức nhớ là `null` ở **mọi** từ | Server đang chạy `sm2` |
| Mức nhớ là `null` ở **một vài** từ, log có `unusable review state` | Dữ liệu của riêng thẻ đó không nhất quán. Các từ khác không bị ảnh hưởng. Báo người phụ trách kèm mã từ (`vocabulary`) trong log, không tự sửa |
| Vừa bấm Quên mà từ vẫn trong hàng đợi | Đúng thiết kế: từ được ôn lại trong hôm nay |
| Chấm thẻ báo chưa rõ kết quả | Đối chiếu POST, `review_logs` và lần đọc trạng thái của đúng từ theo mục 5 |
| Từ cũ đột nhiên có khoảng ôn khác hẳn sau một lần chấm | Đúng thiết kế: thẻ SM-2 vừa được quy đổi sang FSRS |
| Chỉ chấm thẻ bị 500, xem thì bình thường | Giờ của máy chủ. Server từ chối khi giờ hiện tại nhỏ hơn lần ôn trước |
| Ngày ôn lệch một ngày | Ngày tính theo `Asia/Ho_Chi_Minh`, đến hạn lúc 00:00 giờ Việt Nam |

Khi báo lỗi, gửi `traceId` trong response và đoạn log cùng mã. Không gửi file `.env`, token hay bản sao lưu.

## 5. Chấm thẻ báo chưa rõ kết quả

1. Ghi giờ bấm, thời gian chờ, phiên bản app và loại exception ở bản debug. Ghi `X-Request-Id` hoặc `traceId` nếu có. Trong lúc đối chiếu, giữ nguyên thẻ để tránh trộn với lượt kế tiếp.
2. Tìm `POST /api/v1/flashcards/review` trong log truy cập và đếm `review_logs` theo cả user, từ và cửa sổ thời gian của lần bấm. Lấy mốc trước và sau khi xử lý. Đối chiếu thời điểm `lastReviewedAt` của thẻ trong hàng đợi với `GET /api/v1/flashcards/{vocabularyId}/memory`.
3. Nếu Android chưa xác minh được, kiểm tra kết nối rồi dùng **Kiểm tra lại**. Nút này đọc trạng thái của từ. Khi server xác nhận lượt đã lưu, app tự sang thẻ tiếp theo, kể cả khi lượt Quên vẫn đến hạn.

| Quan sát | Hướng kiểm tra |
|---|---|
| Server chưa thấy POST và không có log ôn mới | DNS, đường mạng và kết nối HTTP. Tái hiện với nhiều khoảng nghỉ trước khi bấm |
| Có POST trả 2xx và thêm đúng một log ôn | Đường trả phản hồi, lỗi đọc JSON và thời điểm GET xác minh |
| Có POST trả 5xx và không thêm log ôn | Exception trong server theo trace ID. Kiểm migration, kết nối DB và thời gian chờ khóa theo log |
| POST trả 2xx muộn, sau khi client hết thời gian chờ | Đối chiếu thời gian request và commit. Android đọc lại một lần nếu lần đọc đầu thấy thời điểm cũ |

Khi kiểm tra giả thuyết kết nối rảnh, giữ nguyên thiết bị và đường mạng, đo cùng các khoảng chờ trên hai tiến trình dev có `--timeout-keep-alive 5` và `--timeout-keep-alive 75`. Ghi cả lỗi POST, số log ôn và kết nối có được dùng lại. Đây là tham số đối chứng cho phép đo. Chính sách gửi POST của Android vẫn chỉ cho phép một lần cho mỗi lần bấm.

### Cấu hình khi chạy dev và triển khai

Giữ `--timeout-keep-alive 75` trong lệnh Uvicorn khi chạy dev và trong lệnh khởi động của dịch vụ triển khai. Giữ nguyên các tham số host, port và worker của môi trường. Ví dụ cho tiến trình chạy trong container:

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --timeout-keep-alive 75
```

Android thu hồi kết nối rảnh sau 3 giây, sớm hơn cả mặc định 5 giây của Uvicorn trên máy dev chưa cập nhật. Phép đo 5 giây với pool mặc định của OkHttp đã gặp `SocketException` khi dùng lại kết nối tại mốc 6 giây. Một lần bấm chỉ gửi một POST kể cả khi đường truyền ngắt.
