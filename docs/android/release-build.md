# Build bản release Android

Các lệnh chạy trong PowerShell, tại thư mục gốc của repo.

## 1. Build

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
.\gradlew.bat assembleRelease
```

| Cấu hình ký | File ra, trong `app\build\outputs\apk\release\` |
|---|---|
| Đủ ba khóa ở mục 2 | `app-release.apk`, cài được |
| Không có khóa nào | `app-release-unsigned.apk` kèm cảnh báo, **không cài được**, chỉ để kiểm tra code có build được không |
| Thiếu một phần, hoặc sai đường dẫn keystore | Dừng build và nêu tên khóa sai |

Bản debug không cần cấu hình nào ở đây.

Kiểm tra APK đã ký bằng khóa nào:

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\build-tools\36.0.0\apksigner.bat" verify --verbose --print-certs app\build\outputs\apk\release\app-release.apk
```

Kết quả đúng có dòng `Verifies`, và `certificate DN` là tên bạn đặt lúc tạo keystore, **không phải** `CN=Android Debug`. Ghi lại dòng `certificate SHA-256 digest`: mọi bản cập nhật sau này phải có đúng giá trị đó.

Cài lên điện thoại:

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r app\build\outputs\apk\release\app-release.apk
```

## 2. Cấu hình ký

Thêm ba dòng vào `local.properties`. File này đã bị Git bỏ qua, **không commit và không gửi cho ai**.

```properties
releaseStoreFile=C:/duong/dan/toi/owla-release.p12
releaseStorePassword=MẬT_KHẨU_KEYSTORE
releaseKeyAlias=TÊN_KHÓA
```

- **Đường dẫn Windows phải dùng dấu `/`.** Trong file `.properties`, dấu `\` là ký tự đặc biệt và bị mất khi đọc.
- Mật khẩu có dấu `\` thì viết thành `\\`.
- Keystore dạng PKCS12 dùng chung một mật khẩu cho file và khóa, nên không có khóa thứ tư.

## 3. Tạo keystore

**Chỉ làm khi chưa từng có keystore.** Đặt file ngoài repo. Lệnh sẽ hỏi mật khẩu, đừng viết mật khẩu vào dòng lệnh.

```powershell
& "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -storetype PKCS12 -keystore "$HOME\owla-release.p12" -alias owla -keyalg RSA -keysize 4096 -validity 10000
```

> **Mất keystore hoặc mật khẩu thì không cập nhật được app đã cài.** Android chỉ nhận bản mới ký bằng đúng khóa cũ, người dùng sẽ phải gỡ app rồi cài lại. Hãy giữ một bản sao của file ở nơi khác, và lưu mật khẩu trong trình quản lý mật khẩu.

## 4. Đổi địa chỉ server

Địa chỉ của bản release là `releaseApiBaseUrl` trong `gradle.properties`. Nó phải:

- bắt đầu bằng `https://`
- kết thúc bằng `/`
- không trỏ tới `localhost`, `127.0.0.1`, `10.0.2.2` hay `example.invalid`

Sai thì build release dừng, bản debug không bị ảnh hưởng. Dùng thử một địa chỉ khác mà không sửa file:

```powershell
.\gradlew.bat assembleRelease "-PreleaseApiBaseUrl=https://ten-mien-khac/api/v1/"
```

Địa chỉ của bản debug là `debugApiBaseUrl`, mặc định `http://10.0.2.2:8000/api/v1/`.

Bản release chặn toàn bộ HTTP thường. Nó tin các chứng chỉ gốc có sẵn trong máy, cộng thêm ISRG Root X1 (`app/src/main/res/raw/isrg_root_x1.pem`) vì Android 7.0 chưa có chứng chỉ gốc này của Let's Encrypt.

## 5. R8

Bản release được R8 rút gọn: bỏ code và tài nguyên không dùng, đổi tên class. Bản debug thì không.

**Thêm quy tắc** vào `app/src/main/keepRules/rules.keep`, chỉ khi bản release gặp lỗi mà bản debug không có. Dấu hiệu thường gặp là `ClassNotFoundException`, `NoSuchMethodException`, `SerializationException` hoặc `Cannot find class with name`. Quy tắc phải hẹp nhất có thể và kèm comment nói rõ lỗi gì. Không giữ cả package của app.

- Route của Navigation có tham số kiểu enum thì enum đó cần một dòng `-keepnames enum`, vì Navigation tìm nó theo tên class. Thiếu dòng này app dừng ngay khi mở.
- Từ AGP 9, `-keep class A` không giữ hàm khởi tạo. Cần thì viết rõ `-keep class A { <init>(); }`.

Xem quy tắc nào giữ quá nhiều: chạy `.\gradlew.bat analyzeReleaseR8Config`, rồi mở `app\build\outputs\mapping\release\configanalyzer.html`.

### Lưu `mapping.txt`

`mapping.txt` dùng để đổi tên đã rút gọn trong log lỗi về tên gốc. Mỗi lần build ghi đè file này, và **mapping của bản khác không dùng được**. Lưu ngay sau khi build một bản sẽ đưa cho người khác:

```powershell
$apk = "app\build\outputs\apk\release\app-release.apk"
$version = (Get-Content app\build\outputs\apk\release\output-metadata.json -Raw | ConvertFrom-Json).elements[0].versionName
$hash = (Get-FileHash $apk -Algorithm SHA256).Hash.Substring(0, 8).ToLower()
$dir = "$HOME\OwlaReleases\$version-$hash"
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item $apk, app\build\outputs\mapping\release\mapping.txt $dir
```

**Không commit `mapping.txt`**: repo công khai, và file này cho biết toàn bộ tên gốc.

### Đọc log lỗi của bản release

Chép phần lỗi vào `stack.txt`, gồm cả các dòng `at ...`, rồi chạy trong cùng cửa sổ PowerShell đã đặt `JAVA_HOME` ở mục 1:

```powershell
$jar = Get-ChildItem "$HOME\.gradle\caches\modules-2\files-2.1\com.android.tools.build\builder" -Recurse -Filter "builder-*.jar" | Where-Object Name -NotLike "*sources*" | Sort-Object LastWriteTime | Select-Object -Last 1
& "$env:JAVA_HOME\bin\java.exe" -cp $jar.FullName com.android.tools.r8.retrace.Retrace "$HOME\OwlaReleases\<phiên bản>-<mã>\mapping.txt" stack.txt
```

Chọn đúng thư mục bằng mã trong dòng `r8-map-id-...` của log: nó phải trùng `pg_map_id` ở đầu `mapping.txt`.

### Tắt R8 khẩn cấp

Trong `app/build.gradle.kts`, khối `release` → `optimization`, đổi `enable = true` thành `enable = false` rồi build lại. APK lớn hơn, khoảng 19 MB thay vì 5 MB, nhưng ký cùng khóa nên cài đè được.

## 6. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | Máy đang có bản ký bằng khóa khác, thường là bản debug. Phải gỡ: `adb uninstall com.nhom21.english_learning_app`. Dữ liệu của app trên máy sẽ mất, dữ liệu trên server còn nguyên. |
| `File google-services.json is missing` | Tải file từ Firebase Console (Project settings, mục Your apps) và đặt vào `app/`. Bản debug vẫn build được khi thiếu file này, bản release thì không. |
| `Release signing is incomplete` | Thêm các khóa được nêu tên vào `local.properties`, xem mục 2. |
| `releaseStoreFile ... does not point to an existing file` | Kiểm tra đường dẫn và dấu `/`. |
| `keystore password was incorrect` hoặc `No key with alias` | Sai `releaseStorePassword` hoặc `releaseKeyAlias`. |
| `releaseApiBaseUrl must ...` | Xem mục 4. |
