<p align="center"><img src="icon/owla.svg" alt="Owla" width="140"></p>

<h1 align="center">Owla English</h1>

<p align="center">Ứng dụng Android học tiếng Anh theo lộ trình, ôn từ vựng đúng lúc sắp quên.</p>

<p align="center">
  <a href="https://github.com/hngnhatt1712/English_Learning_App/actions/workflows/android.yml"><img src="https://github.com/hngnhatt1712/English_Learning_App/actions/workflows/android.yml/badge.svg?branch=develop" alt="Android"></a>
  <a href="https://github.com/hngnhatt1712/English_Learning_App/actions/workflows/backend.yml"><img src="https://github.com/hngnhatt1712/English_Learning_App/actions/workflows/backend.yml/badge.svg?branch=develop" alt="Backend"></a>
</p>

Đồ án môn Phát triển ứng dụng trên thiết bị di động, Trường Đại học Công nghệ Thông tin, ĐHQG-HCM.

| Nhóm 21 | MSSV |
|---|---|
| Đào Hồng Nhật | 24521247 |
| Dương Quốc Trung | 24521877 |

## Tính năng

- **Học theo lộ trình:** 3 Level (A1, A2, B1), 9 chủ đề, 45 Round. Mỗi chủ đề đi từ học từ mới, nhận biết, ghép cặp, vận dụng đến ôn tổng hợp.
- **Điểm, sao và mở khóa:** đạt từ 70% để mở Round kế tiếp, tối đa 3 sao mỗi Round. Làm lại không làm giảm kết quả tốt nhất.
- **Sửa lỗi cuối Round:** làm lại đúng những câu vừa sai trước khi xem kết quả.
- **Flashcard với FSRS-6:** thuật toán dự đoán khả năng còn nhớ từng từ và xếp lịch ôn khi khả năng đó giảm còn 90%.
- **Trí nhớ của từ và Phòng thí nghiệm trí nhớ:** xem đường cong quên của từng từ, thử các cách ôn khác nhau.
- **Vocabulary Quiz và Ngữ pháp:** 6 bài ngữ pháp có lý thuyết, luyện tập và kiểm tra, có giải thích khi sai.
- **Theo dõi tiến độ:** streak, tổng sao, thống kê từ vựng và lịch sử quiz.
- **Nhắc học:** thông báo hằng ngày và thông báo khi có từ đến hạn ôn.
- **Tài khoản:** đăng ký, đăng nhập, đổi mật khẩu, quên mật khẩu bằng mã OTP qua email. Tiến độ lưu trên server nên đổi máy vẫn học tiếp.
- **Giao diện:** sáng và tối, hiệu ứng âm thanh và rung, linh vật cú Owla.

Ứng dụng cần mạng để hoạt động, chưa hỗ trợ học ngoại tuyến.

## Kiến trúc

```mermaid
flowchart LR
    A["Ứng dụng Android<br/>Kotlin, Jetpack Compose"] -->|HTTPS, JSON| C[Caddy]
    C --> B["Backend FastAPI"]
    B --> D[(PostgreSQL 17)]
    B -->|mã OTP| M[Email SMTP]
    R["Tiến trình nhắc học<br/>10 phút một lần"] --> D
    R --> F[Firebase Cloud Messaging]
    F -->|thông báo| A
```

Backend quyết định mọi kết quả học: đúng sai, điểm, sao, mở khóa, streak và lịch ôn. Ứng dụng chỉ thu thập thao tác và hiển thị.

| Phần | Công nghệ |
|---|---|
| Android | Kotlin 2.2, Jetpack Compose (Material 3), MVVM, Hilt, Retrofit, OkHttp, kotlinx.serialization, Coroutines, DataStore, WorkManager, FCM |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL 17, JWT, Argon2 |
| Vận hành | Docker Compose, Caddy, AWS EC2, GitHub Actions, GitHub Container Registry, UptimeRobot, Healthchecks.io |

## Cấu trúc thư mục

```text
English_Learning_App/
├── app/                    Ứng dụng Android
│   └── src/main/java/com/nhom21/english_learning_app/
│       ├── core/           Mạng, điều hướng, thông báo, âm thanh, thành phần giao diện chung
│       ├── data/           Retrofit API, DTO, repository
│       ├── domain/         Model và use case
│       └── features/       Màn hình theo tính năng: auth, home, round, flashcard, grammar...
├── backend/
│   ├── app/                api, services, repositories, models, schemas, seeds, cli
│   ├── alembic/            Migration
│   ├── research/           Nghiên cứu thuật toán FSRS, app không dùng tới
│   ├── scripts/            Xuất OpenAPI, dựng gói nội dung học
│   └── tests/              Test backend
├── deploy/                 Docker Compose cho production, script deploy, sao lưu, lịch chạy
├── docs/                   Tài liệu
├── icon/                   Hình vẽ gốc (SVG) và script chuyển sang Android
└── .github/workflows/      CI cho Android và backend, deploy
```

## Chạy trên máy

Cần có: Docker Desktop, Android Studio (kèm JDK và Android SDK 37), Git. Lệnh dưới đây dùng PowerShell.

### 1. Lấy code

```powershell
git clone https://github.com/hngnhatt1712/English_Learning_App.git
cd English_Learning_App
```

### 2. Chạy backend

```powershell
cd backend
Copy-Item .env.example .env
```

Mở `.env` và điền các giá trị còn thiếu theo ghi chú trong file. Mật khẩu trong `DATABASE_URL` phải trùng `POSTGRES_PASSWORD`. Sau đó:

```powershell
docker compose --profile app up -d --build
```

Lệnh này bật PostgreSQL, chạy migration, nạp nội dung học rồi mở API.

| Địa chỉ | Nội dung |
|---|---|
| <http://127.0.0.1:8000/health> | Kiểm tra API và database |
| <http://127.0.0.1:8000/docs> | Swagger UI, gửi thử request |

Với cấu hình mẫu, mã OTP quên mật khẩu được in ra log thay vì gửi email: `docker compose logs backend`.

> Không chạy `docker compose down -v`: lệnh này xóa cả database.

### 3. Chạy ứng dụng

Mở thư mục gốc bằng Android Studio, chờ Gradle đồng bộ, chọn máy ảo rồi bấm **Run**. Hoặc dùng dòng lệnh:

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat installDebug
```

Bản debug gọi API tại `http://10.0.2.2:8000/api/v1/`, tức là máy tính đang chạy máy ảo. Thông báo đẩy cần thêm `app/google-services.json` của dự án Firebase. Thiếu file này ứng dụng vẫn chạy, chỉ không nhận thông báo.

Build bản release: [docs/android/release-build.md](docs/android/release-build.md).

## Kiểm thử

| Phần | Lệnh | Hướng dẫn |
|---|---|---|
| Android | `.\gradlew.bat testDebugUnitTest lintDebug` | [running-checks.md](docs/android/running-checks.md) |
| Backend | `.venv\Scripts\python.exe -m tests.run_all --jobs 4`, chạy trong `backend/` | [running-tests.md](docs/backend/running-tests.md) |

GitHub Actions chạy các kiểm tra này trên mọi PR vào `develop` và `main`. Hai check bắt buộc là `android-ci` và `backend-ci`.

## Tài liệu

| Tài liệu | Nội dung |
|---|---|
| [API](docs/api/README.md) | Contract, OpenAPI, Swagger UI |
| [Database](docs/database/README.md) | Sơ đồ quan hệ, mô tả bảng, migration, dữ liệu học |
| [Vận hành server](docs/backend/deploy-runbook.md) | Deploy, quay lui, sao lưu, xử lý sự cố |
| [Vận hành FSRS](docs/backend/fsrs-runbook.md) | Đổi thuật toán ôn tập, xử lý lỗi thường gặp |
| [Đánh giá thuật toán](docs/research/README.md) | So sánh FSRS và SM-2 trên dữ liệu thật |

## Quy trình làm việc

1. Tạo nhánh từ `develop`: `feature/...`, `fix/...` hoặc `chore/...`.
2. Sửa API thì sửa [`api-contract.md`](docs/api/api-contract.md) trước.
3. Mở PR vào `develop`. Chỉ merge khi hai check bắt buộc đều xanh.
4. Deploy bằng workflow **Deploy** sau khi `develop` xanh. Bản phát hành đi từ `develop` vào `main` và gắn tag phiên bản.

**Không commit** `.env`, `local.properties`, `google-services.json`, keystore, khóa Firebase hay file sao lưu database. Repo này công khai.
