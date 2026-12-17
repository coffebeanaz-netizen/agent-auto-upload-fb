# Chạy KHOIARC Studio ra Internet bằng ngrok

Tài liệu này hướng dẫn đưa KHOIARC Studio đang chạy trên một máy Windows ra Internet, có link https cố định, miễn phí, không cần tên miền và không cần mở cổng modem.

Repo đang công khai. Không ghi địa chỉ ngrok, token hay email vào tài liệu và không commit chúng. Địa chỉ ngrok chỉ để trong `.env`.

## Cách hoạt động

```
Nhân viên (trình duyệt) ──https──> ngrok ──đường hầm──> tunnel_ngrok.bat ──> server KHOIARC (127.0.0.1:8000)
```

Hai cửa sổ phải cùng mở trên máy chủ:
- **Server:** `start_web.bat` hoặc `run_forever.bat`.
- **Đường hầm:** `tunnel_ngrok.bat`.

Đóng một trong hai cửa sổ, tắt máy hoặc để máy ngủ thì link ngừng hoạt động.

## Cài đặt lần đầu trên một máy

1. **Cài ngrok:**
   ```
   winget install Ngrok.Ngrok
   ```
   Winget có thể cài một bản rất cũ (đã gặp bản 3.3.1). Bản cũ không đọc được file cấu hình mới và báo lỗi `unknown version '3'`. Cập nhật ngay sau khi cài:
   ```
   ngrok update
   ```
   Nếu `ngrok update` cũng báo lỗi cấu hình thì tạo một file tạm `tam.yml` chỉ chứa dòng `version: "2"`, rồi chạy `ngrok update --config tam.yml`. Kiểm tra bằng `ngrok version`.

2. **Lưu token** (chỉ làm một lần trên mỗi máy):
   - Đăng nhập https://dashboard.ngrok.com, vào **Your Authtoken** và chép lệnh.
   - Mở cửa sổ PowerShell **mới** (cửa sổ mở trước khi cài ngrok sẽ báo "ngrok is not recognized"), dán và chạy:
     ```
     ngrok config add-authtoken <token>
     ```
   - Phải thấy dòng `Authtoken saved to configuration file`. Nếu không thấy, token chưa được lưu.
   - Nếu PowerShell vẫn không nhận lệnh `ngrok`, dùng đường dẫn đầy đủ:
     ```
     & "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe" config add-authtoken <token>
     ```
   - Token được lưu trong `%LOCALAPPDATA%\ngrok\ngrok.yml` trên từng máy, không nằm trong `.env`.

3. **Lấy địa chỉ cố định:**
   - Ở **cùng tài khoản** với token, vào **Domains**. Mỗi tài khoản miễn phí có một địa chỉ dạng `xxx.ngrok-free.dev` (hoặc `.ngrok-free.app`). Nếu chưa có, bấm **Create Domain**.
   - Mở `.env` và thêm dòng:
     ```
     NGROK_DOMAIN=xxx.ngrok-free.dev
     ```
   - Không có dòng này thì `tunnel_ngrok.bat` vẫn chạy, nhưng mỗi lần ngrok cấp một link khác.

## Chạy hằng ngày

1. Nhấp đúp `start_web.bat` hoặc `run_forever.bat`. Chờ dòng `Giao diện web: http://localhost:8000`.
2. Nhấp đúp `tunnel_ngrok.bat`. Cửa sổ phải hiện:
   ```
   Session Status    online
   Forwarding        https://xxx.ngrok-free.dev -> http://127.0.0.1:8000
   ```
3. Gửi link `https://xxx.ngrok-free.dev` cho nhân viên. Link không đổi giữa các lần chạy.
   Lần đầu mở, ngrok hiện trang cảnh báo, bấm **Visit Site** để vào.

Nên tắt chế độ ngủ của máy chủ: Settings → System → Power → Sleep: Never.

## Lỗi thường gặp

| Lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| `ngrok is not recognized` | Cửa sổ lệnh mở trước khi cài ngrok | Mở cửa sổ mới, hoặc dùng đường dẫn đầy đủ ở bước 2 |
| `unknown version '3'` | ngrok bản cũ do winget cài | `ngrok update` (xem bước 1) |
| `ERR_NGROK_320` "domain is reserved for another account" | Token và địa chỉ thuộc hai tài khoản ngrok khác nhau | Lưu lại token của đúng tài khoản sở hữu địa chỉ, hoặc đổi `NGROK_DOMAIN` sang địa chỉ của tài khoản đang dùng |
| `ERR_NGROK_3200` "endpoint is offline" | `tunnel_ngrok.bat` không chạy | Mở `tunnel_ngrok.bat` |
| `ERR_NGROK_8012` "connection refused" | Server KHOIARC chưa bật | Mở `start_web.bat` |
| Lỗi 502 khi trỏ tới `localhost` | ngrok gọi qua IPv6 (`::1`) còn server chỉ nghe IPv4 | `tunnel_ngrok.bat` đã trỏ sẵn tới `127.0.0.1:8000`, không sửa thành `localhost` |

Để biết token đang lưu thuộc tài khoản nào: chạy `tunnel_ngrok.bat`. Khi lỗi, ngrok in email tài khoản trong thông báo. Có thể xem thêm ngày sửa của `%LOCALAPPDATA%\ngrok\ngrok.yml`: ngày cũ nghĩa là token mới chưa được lưu.

## Chuyển sang máy chủ khác

1. **Máy cũ:** đóng cửa sổ ngrok và server, rồi chạy `backup_data.bat`.
   Mỗi địa chỉ ngrok chỉ chạy được trên một máy cùng lúc. Hai server cùng chạy thì agent trả lời khách hai lần.
2. **Máy mới:**
   - `git clone` (hoặc `git pull`), rồi chạy `setup.bat`.
   - Mang file `backups\khoiarc-....zip` sang bằng USB hoặc Drive (không qua GitHub), kéo thả vào `restore_data.bat`. File này mang theo `data\` và `.env`, kể cả dòng `NGROK_DOMAIN`.
   - Làm bước 1 và 2 của phần "Cài đặt lần đầu" (cài ngrok, lưu token). Bước 3 không cần làm lại.
   - Chạy `start_web.bat` rồi `tunnel_ngrok.bat`. Link vẫn như cũ.

## Bảo mật

- Link ngrok là công khai: ai có link đều thấy trang đăng nhập. Đặt mật khẩu mạnh cho mọi tài khoản và chỉ gửi link cho nhân viên.
- Không đưa token ngrok, file `.env` hay file sao lưu lên GitHub hoặc vào khung chat.
- Nghi lộ token: vào dashboard ngrok, **Your Authtoken → Reset**, rồi chạy lại `ngrok config add-authtoken` với token mới.
- Gói miễn phí giới hạn lượng truy cập mỗi tháng, đủ cho vài nhân viên dùng. Khi đông người dùng hơn, chuyển sang tên miền riêng với Cloudflare Tunnel (`docs/TRIEN_KHAI.md`, mục 3B).
