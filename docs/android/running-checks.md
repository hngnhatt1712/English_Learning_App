# Chạy các kiểm tra Android

GitHub Actions chạy các kiểm tra này trên mọi PR vào `develop` và `main`. Check cần bắt buộc trong ruleset là `android-ci`. PR không sửa phần Android thì check này vẫn xanh và không build gì.

Các lệnh dưới đây chạy trong PowerShell, tại thư mục gốc của repo.

## 1. Test, lint và build

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat testDebugUnitTest lintDebug compileDebugAndroidTestKotlin assembleDebug --continue
```

| Lệnh | Kiểm tra | Báo cáo, trong `app\build\reports\` |
|---|---|---|
| `testDebugUnitTest` | Unit test | `tests\testDebugUnitTest\index.html` |
| `lintDebug` | Android Lint, gồm cả chuỗi chưa dịch. Chỉ lỗi mức `error` chặn PR | `lint-results-debug.html` |
| `compileDebugAndroidTestKotlin` | Test trên thiết bị còn biên dịch được. CI không chạy các test này | |
| `assembleDebug` | Build APK debug | |

## 2. Định dạng code

Tải ktlint một lần. Không commit file này.

```powershell
New-Item -ItemType Directory -Force "$HOME\tools" | Out-Null
Invoke-WebRequest https://github.com/pinterest/ktlint/releases/download/1.8.0/ktlint -OutFile "$HOME\tools\ktlint" -UseBasicParsing
(Get-FileHash "$HOME\tools\ktlint" -Algorithm SHA256).Hash -eq "a3fd620207d5c40da6ca789b95e7f823c54e854b7fade7f613e91096a3706d75"
```

Dòng cuối phải in `True`. Kiểm tra:

```powershell
& "$env:JAVA_HOME\bin\java.exe" -jar "$HOME\tools\ktlint" --relative "app/src/**/*.kt" "*.kts" "app/*.kts"
```

**Tự sửa lỗi:** thêm `-F` ngay trước `--relative` rồi chạy lại. Xem lại diff trước khi commit.

Các quy tắc nằm trong `.editorconfig`. Chỉ bật những quy tắc không đụng tới cách xuống dòng, vì bộ mặc định báo hơn 10.000 lỗi với code Compose hiện có.

## 3. Tải APK từ CI

Mở lượt chạy **Android** trên GitHub (cần đăng nhập), kéo xuống mục **Artifacts** và tải `owla-debug-apk`. APK được giữ 7 ngày. Lượt chạy hỏng thì có `android-reports`, chứa báo cáo test và lint.

APK này **khác bản release**:

- Gọi backend trên máy bạn, `http://10.0.2.2:8000/api/v1/`, nên chỉ dùng được với máy ảo.
- Ký bằng khóa debug tạm, mỗi lượt chạy một khóa khác. Máy đang có bản ký bằng khóa khác thì không cài đè được.
- Không nhận thông báo, vì CI không có `google-services.json`.
- Không được R8 rút gọn.

**Đừng gỡ bản release trên điện thoại để cài APK này.** Hãy dùng máy ảo. Cách build bản release: [release-build.md](release-build.md).
