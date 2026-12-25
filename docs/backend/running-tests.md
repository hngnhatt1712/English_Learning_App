# Chạy test backend

Dành cho người phát triển backend và người cấu hình CI. Mọi lệnh chạy trong thư mục `backend/`.

## Chạy toàn bộ bằng một lệnh

```powershell
.venv\Scripts\python.exe -m tests.run_all --jobs 4
```

Trên Linux hoặc macOS thay `.venv\Scripts\python.exe` bằng `.venv/bin/python`.

Lệnh này tự làm bốn việc:

1. Tạo database scratch nếu chưa có.
2. Chạy mọi file `tests/test_*.py`, gồm cả test cần PostgreSQL.
3. Kiểm tra test có để lại schema, bảng hoặc kết nối trong scratch không.
4. Xóa scratch nếu chính nó đã tạo. Scratch có sẵn thì được giữ lại.

Mã thoát là 0 khi mọi test đạt và scratch sạch. Mọi trường hợp khác là 1.

| Tùy chọn | Tác dụng |
|---|---|
| `--jobs N` | Chia file cho N tiến trình, từ 1 đến 8. Mặc định là 1 |
| `--reverse` | Đảo thứ tự file, dùng để tìm test phụ thuộc thứ tự |
| `--no-db` | Bỏ qua test cần PostgreSQL |
| `--junit THƯ_MỤC` | Ghi kết quả JUnit XML, mỗi tiến trình một file |

Thời gian đo trên máy phát triển 4 nhân, Windows 10, PostgreSQL trong Docker:

| Cách chạy | Thời gian |
|---|---|
| `--jobs 4` | khoảng 10 phút |
| `--jobs 1` | khoảng 21 phút |
| `--no-db --jobs 3` | khoảng 2 phút |

## Chuẩn bị lần đầu

1. Python 3.11 trở lên, vì code dùng `datetime.UTC`. Mới chạy thật trên 3.14.6; với 3.11 mới kiểm cú pháp, kiểu dữ liệu và yêu cầu của thư viện.
2. Cài thư viện, gồm cả thư viện chỉ dùng cho test:

   ```powershell
   .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```

3. PostgreSQL 17 chạy trên máy (`localhost` hoặc `127.0.0.1`). `docker compose up -d` dùng `docker-compose.yml` có sẵn.
4. Tài khoản trong `DATABASE_URL` có quyền `CREATEDB` và nối được vào database `postgres`.
5. Các biến bắt buộc, đặt trong `backend/.env` hoặc trong môi trường:

   | Biến | Ghi chú |
   |---|---|
   | `DATABASE_URL` | Trỏ tới database phát triển. Test **không** ghi vào đó, chỉ lấy tên để suy ra tên scratch |
   | `JWT_SECRET_KEY` | Chuỗi ngẫu nhiên từ 32 ký tự. CI nên sinh mới mỗi lần chạy |
   | `MEDIA_BASE_URL` | Kết thúc bằng `/`, dùng HTTPS. Ví dụ `https://media.example.test/static/` |

6. File `api-contract.md` ở thư mục gốc. `test_sprint10_openapi.py` so OpenAPI với mục 5; hai file test FSRS so ví dụ JSON ở mục 7.7 với response thật.

## Database scratch và phần chống chạy nhầm

Tên scratch là tên database phát triển cộng `_scratch_t1`. `tests/db_guard.py` từ chối chạy khi máy chủ không phải máy cục bộ, khi tên có `prod`, `live` hoặc `staging`, hoặc khi đích không phải scratch.

Mỗi file test tạo schema tên ngẫu nhiên rồi xóa, nên nhiều tiến trình dùng chung một scratch được. Schema `public` của scratch phải luôn trống.

Quản lý scratch bằng tay khi cần:

```powershell
.venv\Scripts\python.exe -m tests.db_guard describe
.venv\Scripts\python.exe -m tests.db_guard create-scratch
.venv\Scripts\python.exe -m tests.db_guard drop-scratch
```

Nếu dừng test giữa chừng (tắt cửa sổ, hết giờ), schema tạm có thể còn lại. Lần chạy sau sẽ báo `Scratch database is not empty` và dừng. Khi chắc chắn không ai đang chạy test, dùng `drop-scratch` rồi chạy lại.

## Chạy một phần

Test cần PostgreSQL chỉ chạy khi có `ELA_RUN_DB_TESTS=1` và scratch đã tồn tại:

```powershell
$env:ELA_RUN_DB_TESTS = "1"
.venv\Scripts\python.exe -m tests.db_guard create-scratch
.venv\Scripts\python.exe -m pytest tests/test_db_vocabulary.py -q
.venv\Scripts\python.exe -m tests.db_guard drop-scratch
```

Không đặt biến này thì các file đó được bỏ qua, phần còn lại chạy không cần database:

```powershell
.venv\Scripts\python.exe -m tests.run_all --no-db
```

## Test của phần nghiên cứu

`research/` có bộ test riêng, cần NumPy, SciPy nên dùng môi trường riêng `.venv-research` và không nằm trong `tests.run_all`. Phần `ev01` cần Python 3.12 trở lên. Không cần database hay `.env`.

```powershell
python -m venv .venv-research
.venv-research\Scripts\python.exe -m pip install -r requirements-research.txt
.venv-research\Scripts\python.exe -m pytest research/fsrs/tests
```

## Khi thêm hoặc sửa test

- **Test ghim vào một revision cũ** dùng `metadata_at(revision)` trong `tests/schema_history.py`, không dùng model trong `app/models`. Model luôn mô tả bản mới nhất nên sẽ hỏng ở migration kế tiếp.
- **Thêm migration mới:** thêm revision vào `REVISIONS` và khai báo phần thay đổi bằng `since(...)`. `test_db_schema_history.py` so từng revision với database thật. Không sinh khai báo từ database.
- **Cần schema riêng:** dùng `scratch_schema("tên_ngắn")` trong `tests/scratch_schema.py`. Schema luôn được xóa, kể cả khi test hỏng.
- **Cần user giả không qua database:** dùng `stored_user()` trong `tests/factories.py`. `User(...)` để trống các giá trị mặc định do PostgreSQL điền, ví dụ `auth_version`, nên token của nó bị từ chối 401.
- **Endpoint đã chốt nhưng chưa làm:** đánh dấu 🚧 trong ô Path ở mục 5 của contract. Test yêu cầu endpoint đó chưa có trong OpenAPI. Làm xong thì bỏ dấu.

## Thông tin cho CI

| Mục | Giá trị |
|---|---|
| Dịch vụ | PostgreSQL 17, mở cổng trên `localhost` của runner |
| Cài đặt | `pip install -r requirements-dev.txt` |
| Biến môi trường | `DATABASE_URL`, `JWT_SECRET_KEY`, `MEDIA_BASE_URL` |
| Quyền database | `CREATEDB`, tạo schema và function trong scratch |
| Lệnh | `python -m tests.run_all --jobs 4 --junit test-results` |
| File cần có trong bản checkout | `backend/tests/`, `api-contract.md`, `backend/app/static/media/` |

Bộ test không có test nào bị bỏ qua khi chạy đủ database, nên CI có thể coi `skipped > 0` là lỗi. Các script `s10_be13_*.py` và `run_sprint10_acceptance.py` là công cụ nghiệm thu chạy tay, cần Docker hoặc máy ảo Android và không thuộc bộ test này. `s10_be13_live.py` gửi thông báo thật nên chỉ chạy khi đã đặt đủ bốn biến `S10_BE13_*`; thiếu biến nào script báo tên biến đó rồi dừng.
