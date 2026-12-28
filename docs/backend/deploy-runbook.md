# Vận hành server production

Dành cho người trong nhóm chưa từng đụng vào server. Mỗi việc gồm: khi nào cần, lệnh để sao chép, và kết quả đúng trông thế nào.

Server bị xóa ngày **20/1/2027** (mục 7).

**Ba điều cấm:**

- Không chạy `docker compose down -v`, `docker volume prune` hay `docker system prune --volumes`: chúng xóa database.
- Không dán nội dung `.env`, khóa Firebase, log hay file sao lưu vào chat, issue hoặc PR. Log và file sao lưu có dữ liệu người dùng.
- Không sửa file trong `/opt/owla` ngoài các bước ở đây. Lần deploy sau sẽ ghi đè `docker-compose.prod.yml` và `Caddyfile`.

## 1. Tổng quan

```text
Điện thoại ──HTTPS──> caddy ──> backend ──> db (PostgreSQL 17)
                                  │          ▲        ▲
                                  └─> Gmail  │        │
      Firebase <── reminders (10 phút/lần) ──┘        └── sao lưu (02:30 hằng đêm)

UptimeRobot   ──gọi /health mỗi 5 phút──> caddy
Healthchecks  <──báo "đã xong"── reminders và sao lưu
```

| Thứ | Ở đâu |
|---|---|
| API | `https://owla-api.duckdns.org`, máy EC2 ở vùng Singapore, IP `13.229.100.103` |
| Cấu hình và secret | `/opt/owla/.env`, `/opt/owla/monitor.env`, `/opt/owla/secrets/firebase.json` |
| Script | `/usr/local/sbin/owla-deploy`, `/usr/local/sbin/owla-backup` |
| Lịch chạy | `owla-reminders.timer` (mỗi 10 phút), `owla-backup.timer` (02:30 giờ Việt Nam) |
| Sao lưu hằng đêm | `/opt/owla/backups/nightly/`, giữ 7 bản |
| Sao lưu trước mỗi lần deploy | `/opt/owla/backups/`, giữ 5 bản |
| Lịch sử deploy | `/opt/owla/deploy.log`, chi tiết từng lần trong `/opt/owla/logs/` |

| Ai theo dõi | Báo email khi |
|---|---|
| UptimeRobot | API, database, tên miền hoặc cả máy không trả lời |
| Healthchecks.io | Sao lưu hoặc nhắc học ngừng chạy |

Cấu hình của hai dịch vụ, để tạo lại khi cần:

- **UptimeRobot:** loại **Keyword**, địa chỉ `https://owla-api.duckdns.org/health`, báo khi **không thấy** `"database":"up"`, mỗi 5 phút. Đừng dùng loại HTTP thường: gói miễn phí gọi bằng `HEAD`, còn `/health` chỉ nhận `GET` nên sẽ báo chết liên tục.
- **Healthchecks.io:** check sao lưu có Period 1 day, Grace 2 hours; check nhắc học có Period 10 minutes, Grace 30 minutes. Hai địa chỉ ping nằm trong `/opt/owla/monitor.env`, theo mẫu `deploy/monitor.env.example`.

### Vào server

Cần file khóa `owla-key.pem`, hỏi trưởng nhóm. Trên PowerShell:

```powershell
ssh -i "$HOME\.ssh\owla-key.pem" ubuntu@13.229.100.103
```

**Cách dán lệnh:** dán từng khối một, chờ khối trước chạy xong. Khối nhiều dòng nằm trong `{ }`, hãy dán cả hai dấu ngoặc: thiếu chúng thì `sudo` có thể nuốt mất các dòng phía sau.

**Mỗi lần vào, chạy khối này trước.** Các lệnh `dc` và `sql` ở những mục sau cần nó:

```bash
{
cd /
dc() { sudo -u deploy docker compose --project-directory /opt/owla -f /opt/owla/docker-compose.prod.yml "$@"; }
sql() { dc exec -T db psql -U owla -v ON_ERROR_STOP=1 "$@" < /dev/null; }
dc ps
}
```

Kết quả đúng: ba dòng `backend`, `caddy`, `db`; `backend` và `db` có chữ `healthy`.

## 2. Deploy và quay lui

### Bằng GitHub Actions (cách thường dùng)

1. Merge vào `develop`. Chờ workflow **Backend** xanh hết, gồm cả job `publish`.
2. Vào **Actions → Deploy → Run workflow**, chọn nhánh `develop`, để trống ô commit, bấm **Run workflow**.

Kết quả đúng: dòng cuối của bước "Deploy on the server" là `Done: <mã commit> is live`. Nếu bản mới lỗi, script tự quay về bản cũ và workflow báo đỏ.

**Quay lui:** làm như trên, nhưng điền mã commit đầy đủ (40 ký tự) của bản cũ vào ô commit. Mã các bản đã chạy nằm trong `deploy.log`:

```bash
sudo tail -n 5 /opt/owla/deploy.log
```

### Bằng tay trên server

Khi GitHub Actions không dùng được. Commit phải có image, tức là đã nằm trên `develop`:

```bash
sudo -u deploy owla-deploy MÃ_COMMIT_40_KÝ_TỰ
```

### Cần nhớ

- **Không quay lui được qua một migration.** Script không hạ cấp database, nên bản cũ sẽ từ chối chạy với database mới. Muốn quay lại thì theo mục 5, "Quay lui qua một migration".
- **Trước khi quay về bản cũ hơn `4fed343`**, tắt nhắc học: `sudo systemctl disable --now owla-reminders.timer`. Bản cũ không có dịch vụ `reminders`, nên lịch sẽ báo lỗi mỗi 10 phút.
- **`owla-deploy` không tự cập nhật chính nó**, cũng không cập nhật `owla-backup` và các file systemd. Sửa những file đó thì phải cài lại bằng tay, xem ngay dưới.
- **Gói nội dung học chỉ nạp vào database trống.** Nếu gói mới có thêm dòng mà database chưa có, bước deploy dừng với `loading the content failed` và bản cũ vẫn chạy. Phải viết cách nạp thêm nội dung trước khi deploy.

- **Deploy cần GitHub hoạt động.** `could not download ...` hoặc `no image for this commit` khi commit chắc chắn đúng thường là do GitHub đang lỗi (xem `githubstatus.com`). Chưa có gì thay đổi, chờ rồi chạy lại.

### Cài lại script và file systemd

Khi `deploy/deploy.sh`, `deploy/backup.sh`, `deploy/table-counts.sql` hoặc `deploy/systemd/` thay đổi. Thay mã commit rồi chạy cả khối:

```bash
{
C=MÃ_COMMIT_40_KÝ_TỰ
d=$(mktemp -d)
for f in deploy.sh backup.sh table-counts.sql systemd/owla-{backup,reminders}.{service,timer}; do
  curl -fsSL --retry 5 --create-dirs -o "$d/$f" "https://raw.githubusercontent.com/hngnhatt1712/English_Learning_App/$C/deploy/$f" || echo "KHÔNG TẢI ĐƯỢC $f"
done
}
```

Không có dòng `KHÔNG TẢI ĐƯỢC` nào thì chạy tiếp:

```bash
{
sudo install -o root -g root -m 755 "$d/deploy.sh" /usr/local/sbin/owla-deploy
sudo install -o root -g root -m 755 "$d/backup.sh" /usr/local/sbin/owla-backup
sudo install -o deploy -g deploy -m 644 "$d/table-counts.sql" /opt/owla/table-counts.sql
sudo install -o root -g root -m 644 "$d"/systemd/* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now owla-backup.timer owla-reminders.timer
rm -r "${d:?}"
systemctl list-timers --no-pager 'owla-*'
}
```

Kết quả đúng: hai dòng timer; `owla-backup.timer` có giờ kế tiếp là 02:30.

## 3. Khi nhận email cảnh báo

| Cảnh báo | Xem gì trước | Sửa thế nào |
|---|---|---|
| **UptimeRobot: API down** | Mở `https://owla-api.duckdns.org/health` trên điện thoại dùng 4G | Mở được: lỗi thoáng qua, chờ email phục hồi. Không mở được: làm tiếp các dòng dưới |
| ↳ Không SSH được | AWS Console → EC2, vùng Singapore: trạng thái máy | Máy tắt thì **Start**. Máy bật nhưng treo thì **Reboot**. Mọi container tự chạy lại |
| ↳ SSH được | `dc ps -a` | `backend` không `healthy`: xem log ở mục 4, rồi `dc restart backend`. `db` không `healthy`: `dc logs --tail 50 db`, thường do hết đĩa |
| ↳ Cả ba container đều tốt | `dc logs --tail 50 caddy` và `nslookup owla-api.duckdns.org` | Lỗi chứng chỉ nằm trong log caddy. IP khác `13.229.100.103` thì sửa ở trang DuckDNS |
| ↳ Vừa mới deploy | `sudo tail -n 3 /opt/owla/deploy.log` | Quay lui theo mục 2 |
| **Healthchecks: sao lưu** | `journalctl -u owla-backup.service -n 20 --no-pager` | Theo thông báo, ở bảng dưới |
| **Healthchecks: nhắc học** | `journalctl -u owla-reminders.service -n 20 --no-pager` | Theo `"reason"`, ở bảng dưới |

| Dòng trong log | Nghĩa là | Việc cần làm |
|---|---|---|
| `but the disk is ...% full` | Sao lưu đã xong, nhưng đĩa sắp đầy | Dọn đĩa, xem dưới bảng |
| `still holds the lock` | Một lần deploy bị treo hơn 30 phút | `sudo tail /opt/owla/deploy.log`, rồi chạy lại sao lưu |
| `the database container is not healthy` | Database không chạy | `dc ps -a`, `dc logs --tail 50 db` |
| `pg_dump did not finish`, `is not readable` | Không tạo được bản sao lưu tốt; các bản cũ còn nguyên | Xem dòng lỗi ngay phía trên, kiểm tra đĩa, chạy lại |
| `"reason": "FCM_DISABLED"` | Nhắc học bị tắt trong `.env` | Cố ý thì tạm dừng mục theo dõi. Không thì đặt `FCM_ENABLED=true` |
| `"reason": "FCM_INIT_FAILED"` | Khóa Firebase hỏng hoặc sai | Thay khóa, mục 6 |
| `"reason": "DELIVERY_REQUIRES_REVIEW"` | Có thông báo gửi lỗi | Một lượt lẻ thì bỏ qua. Lặp lại mãi thì kiểm tra khóa ở mục 6 |
| `no such service: reminders` | Đang chạy bản cũ hơn `4fed343` | Deploy lại bản mới, hoặc tắt timer |
| `curl: (...)` | Việc chính đã xong, chỉ không báo được cho Healthchecks | Kiểm tra địa chỉ trong `/opt/owla/monitor.env`; có thể Healthchecks đang lỗi |
| Không có dòng nào mới | Timer bị tắt | `systemctl list-timers --no-pager 'owla-*'`, rồi `sudo systemctl enable --now owla-backup.timer owla-reminders.timer` |

**Dọn đĩa:** xem thứ gì chiếm chỗ, rồi xóa image không dùng và log hệ thống cũ. Hai lệnh cuối không đụng database:

```bash
{
df -h /
docker system df
docker image prune --all --force
sudo journalctl --vacuum-size=200M
}
```

## 4. Xem log

```bash
dc logs --no-color --tail 100 backend
```

**Tìm theo `traceId`.** Mọi lỗi API trả về đều có `error.traceId`, nhưng **chỉ lỗi `500` với `type` là `internal-error` do code hỏng mới ghi mã này vào log**. Lỗi 4xx và `/health` trả 503 chỉ có một dòng truy cập, không kèm mã: tìm theo giờ và đường dẫn.

Dòng nêu nguyên nhân nằm cách dòng có mã vài trăm dòng, nên dùng lệnh lọc này. Thay `MÃ_TRACE`:

```bash
dc logs --no-color --no-log-prefix backend 2>&1 | sed -n '/trace_id=MÃ_TRACE/,$p' | head -n 400 | grep -E '^Unhandled|File "/app/app|^[A-Za-z0-9_.]+(Error|errors\.[A-Za-z]+)\b'
```

Kết quả đúng: dòng đầu là `Unhandled <loại lỗi> trace_id=...`, tiếp theo là các file trong `/app/app`, và dòng lỗi gốc như `psycopg2.errors.UndefinedTable: ...`.

**Log mất khi container được tạo lại**, tức là ở mỗi lần deploy bản khác hoặc đổi `.env`. Cần giữ thì lưu trước:

```bash
dc logs --no-color backend > ~/backend.log
```

Khi deploy lỗi và tự quay lui, 200 dòng cuối của bản hỏng còn trong `/opt/owla/logs/`. Log của sao lưu và nhắc học nằm trong `journalctl`, không bị mất khi deploy.

## 5. Sao lưu và khôi phục

### Sao lưu ngay

Trước khi làm việc gì có rủi ro với dữ liệu:

```bash
{
sudo systemctl start owla-backup.service
journalctl -u owla-backup.service -n 5 -o cat --no-pager
sudo ls -lh /opt/owla/backups/nightly
}
```

Kết quả đúng: một dòng như `20261228T193000Z.dump 159638 bytes 1s`. Tên file là giờ UTC, cộng 7 ra giờ Việt Nam.

### Tải về máy cá nhân

Mỗi tuần một lần, và trước khi tắt server. Trên PowerShell, ở thư mục gốc của repo:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\download-backup.ps1
```

Kết quả đúng: `Downloaded: C:\Users\...\OwlaBackups\....dump` và dòng `SHA-256, same as on the server`. File chứa email và mật khẩu đã băm của người dùng: không gửi cho ai, không để trong repo.

### Khôi phục thử

Để biết chắc một bản sao lưu dùng được. Việc này chạy trong một PostgreSQL tạm, không đụng production.

Trên server, với bản mới nhất:

```bash
{
f=$(sudo ls /opt/owla/backups/nightly | tail -n 1); echo "$f"
docker run -d --name owla-restore-test --network none --memory 256m -e POSTGRES_USER=owla -e POSTGRES_DB=owla -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17
until docker exec owla-restore-test pg_isready -q -h 127.0.0.1 -U owla -d owla; do sleep 1; done
sudo cat "/opt/owla/backups/nightly/$f" | docker exec -i owla-restore-test pg_restore -U owla -d owla --exit-on-error && echo "KHÔI PHỤC ĐƯỢC"
sudo cat /opt/owla/table-counts.sql | docker exec -i owla-restore-test psql -U owla -d owla -At | tee ~/restored.txt
}
```

Kết quả đúng: `KHÔI PHỤC ĐƯỢC`, rồi phiên bản database và số dòng từng bảng. So với production:

```bash
sudo cat /opt/owla/table-counts.sql | dc exec -T db psql -U owla -d owla -At | diff ~/restored.txt - && echo "GIỐNG HỆT"
```

Kết quả đúng: `GIỐNG HỆT`, hoặc chỉ khác ở bảng của người dùng do có hoạt động sau lúc sao lưu (dòng `>` là production). Xong thì xóa:

```bash
docker rm -fv owla-restore-test; rm ~/restored.txt
```

Trên máy cá nhân, với bản đã tải về. Chạy bằng PowerShell ở thư mục gốc của repo, cần Docker Desktop:

```powershell
$f = Get-ChildItem "$HOME\OwlaBackups\*.dump" | Sort-Object Name | Select-Object -Last 1; $f.Name
docker run -d --name owla-restore-test --network none -e POSTGRES_USER=owla -e POSTGRES_DB=owla -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17
do { Start-Sleep 1; docker exec owla-restore-test pg_isready -q -h 127.0.0.1 -U owla -d owla } until ($LASTEXITCODE -eq 0)
docker cp $f.FullName owla-restore-test:/tmp/owla.dump
docker exec owla-restore-test pg_restore -U owla -d owla --exit-on-error /tmp/owla.dump; "Mã thoát: $LASTEXITCODE"
Get-Content deploy\table-counts.sql | docker exec -i owla-restore-test psql -U owla -d owla -At
docker rm -fv owla-restore-test
```

Kết quả đúng: `Mã thoát: 0`, rồi số dòng từng bảng.

### Khôi phục thật

Khi dữ liệu production bị hỏng hoặc xóa nhầm. Hỏi cả nhóm trước, và báo mọi người không deploy trong lúc làm.

**Hậu quả:**

- Mất mọi thứ phát sinh sau thời điểm sao lưu: tài khoản mới, bài đã học, chuỗi ngày.
- Mật khẩu trở về bản cũ. Ai đổi mật khẩu sau lúc đó phải dùng mật khẩu cũ và đăng nhập lại.
- Thông báo nhắc học trong ngày có thể được gửi lại.
- API ngừng vài phút, UptimeRobot có thể gửi email.

Cách làm là khôi phục vào một database **mới** rồi đổi tên, nên database cũ còn nguyên để quay lại. Đừng dùng `pg_restore --clean` đè lên database đang dùng: bảng được thêm sau bản sao lưu sẽ còn sót lại.

**Bước 1. Chọn bản sao lưu và chép riêng ra.** Phải chép trước, vì lần sao lưu ở bước 2 có thể xóa đúng bản cũ nhất.

```bash
sudo ls /opt/owla/backups/nightly
```

```bash
sudo -u deploy cp /opt/owla/backups/nightly/TÊN_FILE.dump /opt/owla/restore.dump
```

Nếu dùng bản trên máy cá nhân, chạy `scp -i "$HOME\.ssh\owla-key.pem" ĐƯỜNG_DẪN_FILE ubuntu@13.229.100.103:restore.dump` bằng PowerShell, rồi trên server chạy `sudo install -o deploy -g deploy -m 600 ~/restore.dump /opt/owla/restore.dump && rm ~/restore.dump`.

Nên khôi phục thử file này trước, theo phần trên.

**Bước 2. Dừng ghi dữ liệu và sao lưu hiện trạng.**

```bash
{
sudo systemctl stop owla-reminders.timer owla-reminders.service
dc stop backend
sudo systemctl start owla-backup.service
journalctl -u owla-backup.service -n 3 -o cat --no-pager
}
```

Nếu database hỏng tới mức không sao lưu được thì vẫn đi tiếp: database cũ không bị xóa.

**Bước 3. Khôi phục vào database mới.**

```bash
{
sql -d postgres -c 'create database owla_restored'
sudo cat /opt/owla/restore.dump | dc exec -T db pg_restore -U owla -d owla_restored --exit-on-error && echo "KHÔI PHỤC ĐƯỢC"
sudo cat /opt/owla/table-counts.sql | dc exec -T db psql -U owla -d owla_restored -At
}
```

Kết quả đúng: `KHÔI PHỤC ĐƯỢC` và số dòng hợp lý. **Không đúng thì dừng ở đây**, chạy `sql -d postgres -c 'drop database owla_restored'` rồi làm bước 5 để API chạy lại với dữ liệu cũ.

**Bước 4. Đổi tên hai database.** Hai lệnh nằm trong một giao dịch, nên hoặc cả hai xong, hoặc không có gì đổi.

```bash
sql -d postgres --single-transaction -c 'alter database owla rename to owla_old' -c 'alter database owla_restored rename to owla'
```

Kết quả đúng: hai dòng `ALTER DATABASE`. Lỗi `owla_old already exists` nghĩa là còn database cũ của lần khôi phục trước; xóa nó như ở cuối mục này rồi chạy lại.

**Bước 5. Cập nhật cấu trúc và bật lại.** Lệnh `migrate` cần khi bản sao lưu cũ hơn một migration; bình thường nó không làm gì.

```bash
{
dc run --rm --no-deps -T migrate < /dev/null
dc up -d --wait --no-deps backend
curl -s https://owla-api.duckdns.org/health; echo
sudo systemctl start owla-reminders.timer
}
```

Kết quả đúng: `/health` có `"database":"up"`. Đăng nhập thử trên app bằng một tài khoản có trong bản sao lưu.

**Quay lại database cũ**, nếu bản khôi phục không như ý:

```bash
{
sudo systemctl stop owla-reminders.timer owla-reminders.service
dc stop backend
sql -d postgres --single-transaction -c 'alter database owla rename to owla_restored' -c 'alter database owla_old rename to owla'
dc up -d --wait --no-deps backend
sudo systemctl start owla-reminders.timer
}
```

**Sau vài ngày, khi chắc chắn mọi thứ ổn**, xóa phần thừa. Không hoàn tác được:

```bash
{
sql -d postgres -c 'drop database if exists owla_old' -c 'drop database if exists owla_restored'
sudo -u deploy rm /opt/owla/restore.dump
}
```

### Quay lui qua một migration

Khi bản mới đã chạy migration và phải quay về bản trước đó. Mất dữ liệu phát sinh sau lần deploy.

1. Ở bước 1, dùng bản sao lưu được tạo ngay trước lần deploy đó: `sudo ls /opt/owla/backups` và chọn file `...-before-<mã bản mới>.dump`. Đường dẫn là `/opt/owla/backups/TÊN_FILE.dump`, không có `nightly/`.
2. Làm bước 2, 3 và 4.
3. **Bỏ qua bước 5.** Deploy bản cũ thay vào đó, rồi bật lại nhắc học:

```bash
{
sudo -u deploy owla-deploy MÃ_COMMIT_BẢN_CŨ
sudo systemctl start owla-reminders.timer
}
```

Kết quả đúng: `Done: ... is live`. Trong lúc này backend đang dừng, nên kiểm tra GitHub hoạt động bình thường trước khi bắt đầu.

## 6. Đổi secret

Khi secret bị lộ, người giữ secret rời nhóm, hoặc đến hạn. Chạy khối ở mục 1 trước. Các lệnh dưới đây không in secret ra màn hình.

### Mật khẩu SMTP

Tạo App Password mới trong tài khoản Google của hộp thư gửi. Chạy riêng dòng này, dán mật khẩu rồi Enter (màn hình không hiện gì):

```bash
read -rsp 'App Password mới: ' p; echo; p=${p// /}; echo "${#p} ký tự"
```

Phải là `16 ký tự`. Sau đó:

```bash
{
sudo -u deploy sed -i "s|^SMTP_PASSWORD=.*|SMTP_PASSWORD=$p|" /opt/owla/.env; unset p
dc up -d --wait --no-deps backend
}
```

Kiểm tra: dùng "Quên mật khẩu" trong app với tài khoản của bạn và nhận được email. Nhận được rồi mới xóa App Password cũ. Không nhận được thì xem `dc logs backend 2>&1 | grep email_send_failed`.

### `JWT_SECRET_KEY`

**Mọi người bị đăng xuất** và phải đăng nhập lại.

```bash
{
sudo -u deploy sed -i "s/^JWT_SECRET_KEY=.*/JWT_SECRET_KEY=$(openssl rand -hex 32)/" /opt/owla/.env
dc up -d --wait --no-deps backend
}
```

Kiểm tra: app đang mở quay về màn đăng nhập, và đăng nhập lại được.

### `PASSWORD_RESET_PEPPER`

Các mã OTP vừa gửi sẽ hết hiệu lực; người đang đặt lại mật khẩu phải xin mã mới.

```bash
{
sudo -u deploy sed -i "s/^PASSWORD_RESET_PEPPER=.*/PASSWORD_RESET_PEPPER=$(openssl rand -hex 32)/" /opt/owla/.env
dc up -d --wait --no-deps backend
}
```

Kiểm tra: xin mã OTP mới và đặt lại mật khẩu được.

### Mật khẩu PostgreSQL

Phải đổi ở **cả hai nơi**: trong database và trong `.env`. Chỉ sửa `.env` thì API không vào được database. API có thể lỗi vài giây.

```bash
{
new=$(openssl rand -hex 32)
echo "alter role owla password '$new';" | dc exec -T db psql -U owla -d owla -q -v ON_ERROR_STOP=1 && sudo -u deploy sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$new/" /opt/owla/.env
unset new
dc up -d --wait --no-deps db backend
curl -s https://owla-api.duckdns.org/health; echo
}
```

Kiểm tra: `/health` có `"database":"up"`. Dữ liệu không bị ảnh hưởng.

### Khóa Firebase

1. Google Cloud Console → project `owla-b055e` → **IAM & Admin → Service Accounts** → tài khoản đang dùng → **Keys → Add key → JSON**.
2. Chép lên server bằng PowerShell, thay đường dẫn file vừa tải:

   ```powershell
   scp -i "$HOME\.ssh\owla-key.pem" ĐƯỜNG_DẪN_FILE ubuntu@13.229.100.103:key.json
   ```

3. Trên server, đặt khóa vào chỗ và gửi thử một lượt:

   ```bash
   {
   sudo install -o 10001 -g 10001 -m 400 ~/key.json /opt/owla/secrets/firebase.json && rm ~/key.json
   sudo ls -ln /opt/owla/secrets
   sudo systemctl start owla-reminders.service
   journalctl -u owla-reminders.service -n 10 -o cat --no-pager
   }
   ```

   Kết quả đúng: quyền `-r--------`, chủ sở hữu `10001`, và `"reason": "OK"`. Điều này chỉ chứng minh khóa đọc được. Khóa chỉ chắc chắn đúng khi `"accepted"` lớn hơn 0, tức là đã có thông báo tới điện thoại.
4. Sau khi có thông báo thật, xóa khóa cũ ở trang **Keys** và xóa file JSON trên máy mình.

### Khóa SSH của GitHub Actions

1. Tạo cặp khóa mới trên máy mình bằng PowerShell, rồi in phần công khai:

   ```powershell
   ssh-keygen -t ed25519 -N '""' -C owla-github-actions -f "$HOME\.ssh\owla_deploy_new"
   Get-Content "$HOME\.ssh\owla_deploy_new.pub"
   ```

2. Trên server, chạy riêng dòng này rồi dán phần công khai (dòng bắt đầu bằng `ssh-ed25519`):

   ```bash
   read -r key
   ```

   Sau đó thay khóa cũ. Khóa cũ hết hiệu lực ngay. Phần `restrict,command=...` buộc khóa chỉ chạy được `owla-deploy`, đừng bỏ:

   ```bash
   echo "restrict,command=\"/usr/local/sbin/owla-deploy\" $key" | sudo tee /home/deploy/.ssh/authorized_keys
   ```

3. GitHub → **Settings → Environments → production → `SSH_PRIVATE_KEY`**: dán toàn bộ nội dung file `owla_deploy_new` (không có đuôi `.pub`). Chép vào clipboard bằng `Get-Content -Raw "$HOME\.ssh\owla_deploy_new" | Set-Clipboard`.
4. Chạy workflow **Deploy** một lần. Thành công thì xóa cặp khóa cũ trên máy mình.

### Địa chỉ ping của Healthchecks.io

Tạo lại địa chỉ ở trang của check, rồi sửa trong `/opt/owla/monitor.env`. Không cần khởi động lại gì:

```bash
sudo -u deploy nano /opt/owla/monitor.env
```

## 7. Tắt server ngày 20/1/2027

Làm đúng thứ tự. **Bước 1 chưa đạt thì không làm bước 2.**

**1. Giữ lại dữ liệu**

- [ ] Trên server, dừng mọi thứ ghi dữ liệu rồi sao lưu lần cuối. UptimeRobot sẽ gửi email, đó là bình thường:

  ```bash
  {
  sudo systemctl disable --now owla-reminders.timer owla-backup.timer
  dc stop backend
  sudo systemctl start owla-backup.service
  journalctl -u owla-backup.service -n 3 -o cat --no-pager
  sudo cat /opt/owla/table-counts.sql | dc exec -T db psql -U owla -d owla -At
  }
  ```

- [ ] Trên máy cá nhân, chạy `download-backup.ps1`. Tên file phải trùng với bản vừa tạo, và có dòng `SHA-256, same as on the server`.
- [ ] Khôi phục thử bản đó trên máy cá nhân (mục 5). Số dòng **từng bảng** phải giống hệt danh sách vừa in trên server.
- [ ] Chép thêm file `.dump` vào một nơi thứ hai mà chỉ bạn mở được, ví dụ USB.

**2. Thu hồi quyền**

- [ ] Google Cloud Console → project `owla-b055e` → **Service Accounts → Keys**: xóa khóa đang dùng trên server.
- [ ] Tài khoản Google của hộp thư gửi → **App passwords**: xóa mật khẩu đã tạo cho Owla.
- [ ] GitHub → **Settings → Environments**: xóa `production`, các secret bên trong mất theo.
- [ ] GitHub → **Actions → Deploy → menu ⋯ → Disable workflow**.

**3. Dừng theo dõi**

- [ ] UptimeRobot: xóa hoặc tạm dừng mục theo dõi.
- [ ] Healthchecks.io: xóa hoặc tạm dừng hai check.

**4. Xóa trên AWS, vùng Singapore (`ap-southeast-1`)**

- [ ] EC2 → **Instances**: chọn máy Owla → **Terminate**. Chờ trạng thái `Terminated`. Không hoàn tác được.
- [ ] EC2 → **Volumes** và **Snapshots**: không còn mục nào của máy này. Còn thì xóa.
- [ ] EC2 → **Elastic IPs**: chọn `13.229.100.103` → **Release**. IP không gắn máy nào vẫn tính tiền.
- [ ] EC2 → **Key Pairs** và **Security Groups**: xóa mục của Owla. Nhóm `default` không xóa được, cứ để đó.

**5. Dọn nốt**

- [ ] DuckDNS: xóa tên miền `owla-api`.
- [ ] Máy cá nhân: xóa `owla-key.pem` và cặp khóa deploy trong thư mục `.ssh`.
- [ ] Sau 1 đến 2 ngày: AWS → **Billing → Bills**, chi phí không tăng thêm. Còn tăng thì xem dịch vụ nào và vùng nào.

## 8. Demo sau ngày 20/1 trên máy cá nhân

Chạy API trên máy mình với dữ liệu của bản sao lưu cuối. Cần Docker Desktop, Android Studio, điện thoại và cáp USB. Không còn thông báo đẩy; mã OTP hiện trong log thay vì gửi email.

**1. Cấu hình.** Trong `backend/`, nếu chưa có `.env` thì chép từ `.env.example` và điền `POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `PASSWORD_RESET_PEPPER`. Đặt dòng này để ảnh và âm thanh tải được qua cáp USB:

```dotenv
MEDIA_BASE_URL=http://127.0.0.1:8000/static/
```

**2. Dựng API và nạp dữ liệu.** Chạy từng dòng trong `backend/`, thay đường dẫn file sao lưu. Các lệnh dùng `POSTGRES_USER=postgres` và `POSTGRES_DB=english_learning_app` như trong `.env.example`. Dữ liệu dev đang có được giữ lại dưới tên `english_learning_app_dev`:

```powershell
docker compose --profile app up -d --build
docker compose stop backend
docker cp ĐƯỜNG_DẪN_FILE.dump english_learning_app_db:/tmp/owla.dump
docker compose exec -T db createdb -U postgres owla_demo
docker compose exec -T db pg_restore -U postgres -d owla_demo --no-owner --exit-on-error /tmp/owla.dump
docker compose exec -T db psql -U postgres -d postgres --single-transaction -c 'alter database english_learning_app rename to english_learning_app_dev' -c 'alter database owla_demo rename to english_learning_app'
docker compose --profile app up -d
```

Kết quả đúng: mở `http://127.0.0.1:8000/health` thấy `"database":"up"`.

**3. Cài app lên điện thoại.** Bật USB debugging, cắm cáp, chạy ở thư mục gốc của repo:

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" reverse tcp:8000 tcp:8000
.\gradlew.bat :app:installDebug "-PdebugApiBaseUrl=http://127.0.0.1:8000/api/v1/"
```

Đăng nhập bằng tài khoản có trong bản sao lưu. Rút cáp rồi cắm lại thì phải chạy lại lệnh `adb reverse`. Quên mật khẩu thì xem mã bằng `docker compose logs backend`.

**Trở lại dữ liệu dev:**

```powershell
docker compose stop backend
docker compose exec -T db psql -U postgres -d postgres --single-transaction -c 'alter database english_learning_app rename to owla_demo' -c 'alter database english_learning_app_dev rename to english_learning_app'
docker compose --profile app up -d
```
