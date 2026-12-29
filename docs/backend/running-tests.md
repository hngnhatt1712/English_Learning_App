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

3. PostgreSQL 17 chạy trên máy (`localhost` hoặc `127.0.0.1`). `docker-compose.yml` có hai cách bật, chọn một:

   ```powershell
   # Chỉ database, đủ để chạy test
   docker compose up -d

   # Database và API ở http://127.0.0.1:8000, tự migrate và nạp nội dung học
   docker compose --profile app up -d --build
   ```

   Muốn thử với điện thoại thật, đặt `BACKEND_BIND=0.0.0.0` trong `.env`. Không chạy `docker compose down -v` ở đây: lệnh đó xóa database phát triển.
4. Tài khoản trong `DATABASE_URL` có quyền `CREATEDB` và nối được vào database `postgres`.
5. Các biến bắt buộc, đặt trong `backend/.env` hoặc trong môi trường. `backend/.env.example` liệt kê mọi biến:

   | Biến | Ghi chú |
   |---|---|
   | `DATABASE_URL` | Trỏ tới database phát triển. Test **không** ghi vào đó, chỉ lấy tên để suy ra tên scratch |
   | `JWT_SECRET_KEY` | Chuỗi ngẫu nhiên từ 32 ký tự. CI nên sinh mới mỗi lần chạy |
   | `MEDIA_BASE_URL` | Kết thúc bằng `/`, dùng HTTPS. Ví dụ `https://media.example.test/static/` |

6. File `docs/api/api-contract.md`. `test_sprint10_openapi.py` so OpenAPI với mục 5; hai file test FSRS so ví dụ JSON ở mục 7.7 với response thật.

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

## Đo tải bằng tay

`tests/s11_be01_load.py` gửi cùng lúc 60 rồi 100 lượt `GET /home`, sau đó 50 lượt đăng nhập vào một server đang chạy. Công cụ này không thuộc `tests.run_all`.

Mỗi lượt trong 50 lượt đăng nhập dùng một tài khoản ngẫu nhiên không tồn tại nên kết quả đúng là 401. Server vẫn chạy Argon2 cho các lượt này, vì vậy vẫn đo đúng tải. Một lần chạy tốn 51 lượt đăng nhập, dưới giới hạn 60 lượt mỗi phút của một IP: **chờ một phút giữa hai lần chạy**, nếu không sẽ có lượt nhận 429.

Tài khoản dùng để đo phải chọn Level trước (`PUT /api/v1/profile`). Email hoặc username và mật khẩu lấy từ hai biến môi trường, không ghi vào lệnh:

```powershell
# Cửa sổ 1: server, không dùng --reload
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8011 --log-level warning

# Cửa sổ 2
$env:LOAD_IDENTIFIER = "..."
$env:LOAD_PASSWORD = "..."
.venv\Scripts\python.exe -m tests.s11_be01_load --base-url http://127.0.0.1:8011
```

Thêm `--insecure` khi thử với chứng chỉ tự ký trên máy mình. Không dùng tùy chọn này với server thật.

Mỗi bước in số lượt theo mã HTTP, tổng thời gian và lượt chậm nhất. Mã thoát là 0 khi mọi lượt `GET /home` trả 200 và mọi lượt đăng nhập trả 401, ngược lại là 1.

Bốn biến cấu hình quyết định kết quả. Tất cả đều có giá trị mặc định nên không bắt buộc đặt trong `.env`:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DB_POOL_SIZE` | 5 | Số kết nối database giữ sẵn |
| `DB_MAX_OVERFLOW` | 10 | Số kết nối được mở thêm khi cần |
| `MAX_CONCURRENT_REQUESTS` | 12 | Số request chạy cùng lúc, các request sau chờ tới lượt. File trong `/static/media/` không tính |
| `MAX_CONCURRENT_PASSWORD_HASHES` | 2 | Số lượt Argon2 chạy cùng lúc, mỗi lượt cần khoảng 64 MB RAM |

`MAX_CONCURRENT_REQUESTS` phải nhỏ hơn `DB_POOL_SIZE + DB_MAX_OVERFLOW`, nếu không app dừng ngay khi khởi động. Các giới hạn tính cho mỗi tiến trình, nên chạy nhiều worker thì số kết nối và RAM nhân lên theo số worker.

## Giới hạn đăng nhập và đăng ký

Vượt giới hạn thì API trả `429 rate-limited` kèm `Retry-After` (contract §7.2). Hai biến đều có giá trị mặc định:

| Biến | Mặc định | Đếm theo |
|---|---|---|
| `LOGIN_ATTEMPTS_PER_MINUTE` | 10 | IP và tài khoản, cho `/auth/login` |
| `AUTH_ATTEMPTS_PER_MINUTE_PER_IP` | 60 | IP, tính chung `/auth/login` và `/auth/register` |

Bộ đếm nằm trong bộ nhớ của tiến trình: khởi động lại server là về 0, và chạy nhiều worker thì mỗi worker đếm riêng.

**Thử trên emulator:** mọi request từ emulator, và từ mọi emulator trên cùng máy, dùng chung một IP. Nếu bị chặn khi thử nhiều lần, đặt số lớn hơn trong `backend/.env` rồi khởi động lại server:

```dotenv
LOGIN_ATTEMPTS_PER_MINUTE=1000
AUTH_ATTEMPTS_PER_MINUTE_PER_IP=1000
```

Trên server, đặt hai biến này trong `.env` cạnh `docker-compose.prod.yml` rồi chạy lại `up -d`; không phải build lại image.

**Trong test:** fixture `empty_auth_limiter` ở `tests/conftest.py` xóa bộ đếm trước mỗi test. Một test đăng nhập quá 10 lần cùng tài khoản vẫn nhận 429.

## Gói nội dung học

`app/seeds/content_package.json` chứa toàn bộ nội dung học để nạp vào database trống ở production. Phải dựng lại gói khi sửa nội dung seed hoặc thêm migration. `test_content_package.py` báo lỗi nếu gói không khớp Alembic head, nhưng **không** phát hiện được nội dung seed đã đổi; việc đó cần lệnh so sánh dưới đây.

```powershell
# Dựng lại và so với file trong repo, khác thì mã thoát là 1
.venv\Scripts\python.exe scripts/build_content_package.py

# Dựng lại và ghi đè file
.venv\Scripts\python.exe scripts/build_content_package.py --write
```

Lệnh cần Docker, mất khoảng 1 đến 2 phút, chạy trên database tạm và không đụng database phát triển. Để xem một database lệch gói ở đâu (chỉ đọc), dùng `python -m app.seeds.content_package --check`.

## Lint

Ruff được cài cùng `requirements-dev.txt`. Quy tắc nằm trong `ruff.toml`.

```powershell
# Code ứng dụng, theo quy tắc của dự án
.venv\Scripts\ruff.exe check app

# Các thư mục chưa dọn: chỉ tìm lỗi cú pháp và tên chưa khai báo
.venv\Scripts\ruff.exe check --isolated --select E9,F63,F7,F82 alembic scripts tests
```

Thêm `--fix` vào lệnh đầu để tự sửa các lỗi an toàn. Dự án chưa dùng `ruff format`. Muốn đổi phiên bản Ruff, chỉ sửa trong `requirements-dev.txt`; CI đọc phiên bản từ đó.

## OpenAPI

`docs/api/openapi.json` là bản mô tả API xuất từ code. Phải xuất lại và commit cùng thay đổi khi sửa path, method, schema request hoặc response, mã trạng thái, tag, `summary`, mô tả hay `APP_VERSION`, và khi nâng phiên bản FastAPI hoặc Pydantic làm spec đổi theo.

```powershell
# So với file trong repo, khác thì in path và schema bị khác, mã thoát là 1
.venv\Scripts\python.exe scripts/export_openapi.py

# Xuất lại
.venv\Scripts\python.exe scripts/export_openapi.py --write
```

Lệnh không cần database và không phụ thuộc `.env`. Không sửa file JSON bằng tay.

Sau khi xuất, kiểm tra quy ước bằng Spectral. Chạy từ thư mục gốc, bằng PowerShell, cần Docker:

```powershell
docker run --rm --network none -v "${PWD}:/repo:ro" stoplight/spectral:6.17.1 lint /repo/docs/api/openapi.json --ruleset /repo/backend/.spectral.yaml --fail-severity=warn
```

Quy tắc nằm trong `backend/.spectral.yaml`. Ngoài bộ `spectral:oas`, dự án yêu cầu:

- Path nghiệp vụ nằm dưới `/api/v1`, viết `kebab-case`. Ngoại lệ duy nhất là `/health`.
- Field JSON viết `camelCase`.
- Mọi response 4xx và 5xx khai báo `"model": ApiResponse[None]`.
- Tag mới phải có trong `OPENAPI_TAGS` ở `app/main.py`.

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

Workflow là `.github/workflows/backend.yml`. Nó chạy khi có PR hoặc push vào `develop`, `main`, và khi bấm **Run workflow**.

| Job | Kiểm tra | Chạy lại trên máy |
|---|---|---|
| `changes` | PR có đụng backend không. Nếu không, năm job `lint`, `test`, `content`, `openapi`, `image` được bỏ qua | |
| `secrets` | Secret trong toàn bộ lịch sử Git | Lệnh gitleaks bên dưới |
| `lint` | `app` theo quy tắc của dự án; `alembic`, `scripts`, `tests` chỉ kiểm cú pháp và tên chưa khai báo; `deploy/*.sh` kiểm bằng ShellCheck | Hai lệnh ở mục Lint; `docker run --rm -v "${PWD}:/repo:ro" koalaman/shellcheck:v0.9.0 /repo/deploy/deploy.sh /repo/deploy/backup.sh` từ thư mục gốc |
| `test` | Toàn bộ test với PostgreSQL 17, không test nào bị bỏ qua | `python -m tests.run_all --jobs 4` |
| `content` | Gói nội dung học khớp với seed | `python scripts/build_content_package.py` |
| `openapi` | `docs/api/openapi.json` khớp với code và đúng quy ước | Các lệnh ở mục OpenAPI |
| `image` | Build image, so file với Git, chạy thử stack production qua HTTPS, gồm giới hạn đăng nhập, khởi động dịch vụ `reminders` khi FCM tắt, rồi sao lưu bằng `deploy/backup.sh` và khôi phục thử | Các lệnh trong job, với `deploy/docker-compose.prod.yml` |
| `backend-ci` | Tổng hợp các job trên. **Đây là check bắt buộc duy nhất** | |
| `publish` | Đẩy image đã thử, chỉ khi push vào `develop` | |

**Trước khi push:** CI không đặt `ENV` nên app chạy ở chế độ `production`, còn `.env` ở máy dev có thể che lỗi chỉ xuất hiện ở chế độ này. Hãy chạy test với cấu hình giống CI trong một cửa sổ PowerShell riêng rồi đóng cửa sổ đó, vì biến môi trường được ưu tiên hơn `.env`: `$env:ENV="production"; $env:EMAIL_BACKEND="console"; $env:MEDIA_BASE_URL="https://media.example.test/static/"; .venv\Scripts\python.exe -m tests.run_all --jobs 4`

Các lệnh trong bảng chạy từ `backend/`. Riêng gitleaks chạy từ thư mục gốc, bằng PowerShell:

```powershell
docker run --rm -v "${PWD}:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git --config /repo/.gitleaks.toml --log-opts=--all --redact -v /repo
```

Kết quả phải có `commits scanned` lớn hơn 0: khi Git lỗi, công cụ quét 0 commit mà vẫn báo sạch. Nếu nó báo nhầm dữ liệu giả, thêm đúng file và đúng giá trị vào `.gitleaks.toml`. Nếu là secret thật, đổi secret đó ngay, vì repo công khai.

**Xem lỗi:** mở `backend-ci` để biết job nào hỏng, rồi mở job đó. Khi `test` hỏng, file JUnit nằm ở mục **Artifacts** của lượt chạy, giữ 7 ngày. Khi `image` hỏng, log container nằm ở bước `Show the container logs of a failed run`.

**Image:** `ghcr.io/hngnhatt1712/owla-backend:<mã commit đầy đủ>`, không có tag `latest`. Trang tóm tắt của lượt chạy ghi sẵn dòng `BACKEND_IMAGE` để chép vào `.env` trên server.

**Thêm job kiểm tra mới:** cho job `needs: changes` với cùng điều kiện `if`, rồi thêm tên vào `needs` của `backend-ci`.

Môi trường của job `test`:

| Mục | Giá trị |
|---|---|
| Dịch vụ | PostgreSQL 17, mở cổng trên `127.0.0.1` của runner |
| Cài đặt | `pip install -r requirements-dev.txt` |
| Biến môi trường | `DATABASE_URL`, `JWT_SECRET_KEY` (sinh mới mỗi lượt), `MEDIA_BASE_URL` |
| Quyền database | `CREATEDB`, tạo schema và function trong scratch |
| File cần có trong bản checkout | `backend/tests/`, `docs/api/api-contract.md`, `backend/app/static/media/` |

Bộ test không có test nào bị bỏ qua khi chạy đủ database, nên CI coi `skipped > 0` là lỗi. Các script `s10_be13_*.py` và `run_sprint10_acceptance.py` là công cụ nghiệm thu chạy tay, cần Docker hoặc máy ảo Android và không thuộc bộ test này. `s10_be13_live.py` gửi thông báo thật nên chỉ chạy khi đã đặt đủ bốn biến `S10_BE13_*`; thiếu biến nào script báo tên biến đó rồi dừng.
