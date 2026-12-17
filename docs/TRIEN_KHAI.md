# Đưa KHOIARC Studio lên mạng: máy văn phòng + Cloudflare Tunnel

Máy văn phòng chạy KHOIARC Studio. Cloudflare Tunnel tạo một đường kết nối từ máy ra Cloudflare,
nên người dùng mở được trang bằng HTTPS từ bất kỳ đâu.
- Không cần mở cổng modem.
- Không cần IP tĩnh.
- Miễn phí.

Sau này chuyển sang VPS thì xem mục 8.

## 1. Chuẩn bị
- Repo GitHub chuyển sang **Private**.
- Máy văn phòng phải luôn bật:
  - Vào **Settings → System → Power**, mục **Sleep**, chọn **Never** (Không bao giờ).
  - Nếu là laptop, chọn luôn **Never** cho trường hợp đóng nắp máy.
- Nên dùng mạng dây hoặc Wi-Fi ổn định.
- Đổi mật khẩu các tài khoản trên trang web (mục Thành viên). Mật khẩu dài từ 12 ký tự trở lên.

## 2. Cài cloudflared
Mở PowerShell **bằng quyền Administrator** rồi chạy:
```powershell
winget install Cloudflare.cloudflared
```
Cài xong, đóng PowerShell rồi mở lại.

## 3A. Thử nhanh (không cần tài khoản, không cần tên miền)
1. Nhấp đúp `start_web.bat`.
2. Nhấp đúp `tunnel_quick.bat`. Trong cửa sổ hiện một link dạng `https://xxxx.trycloudflare.com`.
3. Mở link đó trên điện thoại bằng 4G để kiểm tra.

Link này **đổi mỗi lần chạy** và tắt cửa sổ là mất. Chỉ dùng để thử.

## 3C. Link cố định miễn phí bằng ngrok (không cần tên miền)
Hướng dẫn đầy đủ và cách sửa lỗi: `docs/CHAY_BANG_NGROK.md`.

1. Cài: `winget install Ngrok.Ngrok`, rồi mở lại cửa sổ dòng lệnh.
2. Tạo tài khoản miễn phí ở https://dashboard.ngrok.com/signup.
3. Vào **Your Authtoken**, chép lệnh `ngrok config add-authtoken ...` và chạy trong cửa sổ dòng lệnh (chỉ một lần).
   Token là bí mật: không dán vào chat hay vào tài liệu.
4. Vào **Domains**, lấy địa chỉ miễn phí dạng `xxx.ngrok-free.app`.
5. Mở `.env`, thêm dòng `NGROK_DOMAIN=xxx.ngrok-free.app`.
6. Chạy server (`start_web.bat` hoặc `run_forever.bat`), rồi nhấp đúp `tunnel_ngrok.bat`.
   Trang ở `https://xxx.ngrok-free.app`, địa chỉ không đổi giữa các lần chạy.

Lần đầu mở bằng trình duyệt, ngrok hiện trang cảnh báo, bấm **Visit Site** để vào. Gói miễn phí giới hạn lượng truy cập
mỗi tháng, đủ cho vài nhân viên dùng.

## 3B. Dùng lâu dài với tên miền riêng
1. **Mua tên miền**, ví dụ `khoiarc.vn` hoặc `khoiarc.com`.
2. **Đưa tên miền vào Cloudflare:**
   - Tạo tài khoản miễn phí tại https://dash.cloudflare.com.
   - Bấm **Add a domain** (Thêm tên miền), nhập tên miền, chọn gói **Free**.
   - Cloudflare cho 2 nameserver. Vào trang quản lý của nơi bán tên miền, đổi nameserver thành 2 địa chỉ đó.
   - Chờ từ vài phút đến vài giờ để thay đổi có hiệu lực.
3. **Tạo tunnel:**
   - Trong Cloudflare, vào **Zero Trust → Networks → Tunnels → Create a tunnel**.
   - Chọn **Cloudflared**, đặt tên `khoiarc-studio`.
   - Chọn **Windows**. Cloudflare hiện lệnh dạng `cloudflared.exe service install eyJ...`.
   - Mở PowerShell **Administrator**, dán và chạy lệnh đó. Tunnel được cài thành dịch vụ Windows và tự chạy khi bật máy.
4. **Gắn tên miền:**
   - Ở bước **Public Hostname**, nhập Subdomain `studio`, Domain chọn tên miền của bạn.
   - Phần Service: Type chọn **HTTP**, URL nhập `localhost:8000`.
   - Bấm **Save**. Trang sẽ ở địa chỉ `https://studio.<tên-miền>`.
5. **(Nên làm) Thêm một lớp khóa:**
   - Vào **Zero Trust → Access → Applications → Add an application → Self-hosted**, chọn `studio.<tên-miền>`.
   - Ở phần Policy, chọn **Allow** và nhập email của từng thành viên.
   - Khi mở trang, Cloudflare gửi mã về email, nhập đúng mã mới vào được trang đăng nhập.
   - Lớp này miễn phí đến 50 người, và chặn được người lạ dò mật khẩu.
   - Agent không bị ảnh hưởng, vì agent tự gọi ra Facebook chứ không nhận kết nối từ ngoài vào.

## 4. Tự chạy server khi bật máy
1. Mở **Task Scheduler** (gõ "Task Scheduler" vào ô tìm kiếm của Windows), bấm **Create Task**.
2. Tab **General**:
   - Name: `KHOIARC Studio`.
   - Chọn **Run whether user is logged on or not**.
3. Tab **Triggers**: bấm **New**, chọn **At startup**.
4. Tab **Actions**: bấm **New**.
   - Program: `D:\Agent-auto-upload-fb\run_forever.bat`
   - Start in: `D:\Agent-auto-upload-fb`
5. Tab **Settings**: bỏ chọn **Stop the task if it runs longer than**.
6. Bấm OK và nhập mật khẩu Windows.

`run_forever.bat` tự mở lại server nếu bị lỗi. Nhật ký chạy nằm ở `data\server.log`.

Khi đã dùng Task Scheduler thì **không mở thêm `start_web.bat`**. Hai server không chạy chung cổng 8000 được.

## 5. Sao lưu hằng ngày
- Tạo thêm một task trong Task Scheduler:
  - Trigger: **Daily**, ví dụ lúc 23:00.
  - Action: `D:\Agent-auto-upload-fb\backup_data.bat`.
- File zip nằm trong `backups\`, giữ 30 bản gần nhất.
- Mỗi bản có cả `.env` (key, token), nên phải giữ riêng tư.
- Nên chép `backups\` sang Google Drive hoặc ổ cứng khác định kỳ.

## 6. Kiểm tra
- Mở `https://studio.<tên-miền>` trên điện thoại dùng 4G, đăng nhập được là đạt.
- Trang **Chăm sóc khách hàng** có "Lần gần nhất" cập nhật mỗi 10 giây, nghĩa là agent đang chạy.
- Thử khởi động lại máy, không đăng nhập Windows, rồi mở trang từ điện thoại. Vẫn vào được nghĩa là phần tự chạy đã ổn.

## 7. Bảo mật đã có sẵn trong code
- Quản trị viên đầu tiên chỉ tạo được khi **ngồi tại máy chủ** (mở `http://localhost:8000`). Người truy cập
  qua tunnel không tạo được.
- Khóa đăng nhập sau 5 lần sai, tính theo IP thật của người dùng (lấy từ header của Cloudflare).
- Cookie đăng nhập chỉ gửi qua HTTPS khi truy cập qua tunnel.
- Server chỉ nhận kết nối từ chính máy (`127.0.0.1`). Máy khác trong mạng LAN cũng phải đi qua tên miền.

## 8. Khi chuyển sang VPS
- Code dùng lại nguyên vẹn. Trên VPS (Ubuntu), cần làm:
  - Cài Python 3.12, chạy `pip install -r requirements.txt`.
  - Chép `data\` và `.env` sang.
  - Chạy server bằng `systemd`, đặt **Caddy** phía trước để có HTTPS.
- Tạo tài khoản qua SSH: `python -m autopost adduser <tên> --role admin`.
- Chỉ chạy **1 tiến trình**: phiên đăng nhập và agent nằm trong bộ nhớ.
- Khi cần, nhờ Claude viết file `systemd` và `Caddyfile`.

## 9. Chuyển sang một máy chủ khác

1. Trên máy mới: `git clone https://github.com/coffebeanaz-netizen/agent-auto-upload-fb.git`.
2. Nhấp đúp `setup.bat`: tải Python, thư viện và ffmpeg vào `runtime\`, rồi chạy test. Cuối cùng phải thấy `OK`.
3. Trên máy cũ: tắt server (đóng cửa sổ `start_web.bat`/`run_forever.bat`), rồi chạy `backup_data.bat`.
   Mang file `backups\khoiarc-....zip` sang máy mới bằng USB hoặc Google Drive.
   File này chứa token và dữ liệu khách hàng: KHÔNG đưa lên GitHub, không gửi qua chat.
4. Trên máy mới: kéo file zip thả vào `restore_data.bat`. Nếu đã có `data\` hoặc `.env`, bản cũ được
   đổi tên thành `*.truoc-khoi-phuc-<thời gian>` chứ không bị xóa.
5. `winget install Cloudflare.cloudflared` (mở lại cửa sổ dòng lệnh sau khi cài).
6. Chạy `run_forever.bat`, rồi `tunnel_ngrok.bat` (mục 3C, cần cài ngrok và lưu token trên máy mới), hoặc `tunnel_quick.bat` (mục 3A) hoặc tunnel tên miền riêng (mục 3B:
   chép thêm thư mục `%USERPROFILE%\.cloudflared` từ máy cũ).

Quan trọng: chỉ để một máy chạy server. Nếu máy cũ vẫn chạy, agent trên hai máy sẽ cùng trả lời
một khách hai lần. Link quick tunnel đổi mỗi lần chạy, nên nhớ gửi link mới cho nhân viên.

Cập nhật code về sau: trên máy chủ chạy `git pull`, rồi tắt và mở lại server.
