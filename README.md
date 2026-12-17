# KHOIARC Studio

Công cụ nội bộ của Page KHÓI Architects: tạo bài viết và ảnh bằng AI, duyệt trước khi đăng,
lên lịch nội dung, dựng video Reels có giọng đọc, và agent chăm sóc khách hàng qua Messenger
và bình luận. Chi tiết chức năng xem `docs/BAO_CAO.md`.

## Cài trên một máy mới (Windows)

1. `git clone https://github.com/coffebeanaz-netizen/agent-auto-upload-fb.git` rồi mở thư mục đó.
2. Nhấp đúp `setup.bat`. Script tải Python 3.12, Pillow, pypdfium2 và ffmpeg vào `runtime\`
   (có kiểm tra checksum), rồi chạy bộ test. Không cần cài Python sẵn.
3. Chép file `.env` và thư mục `data\` từ máy cũ: trên máy cũ chạy `backup_data.bat`,
   mang file `backups\khoiarc-....zip` sang bằng USB hoặc Drive (KHÔNG đưa lên GitHub),
   rồi kéo file zip thả vào `restore_data.bat`.
4. Nhấp đúp `start_web.bat` (hoặc `run_forever.bat` để tự khởi động lại khi lỗi),
   mở http://localhost:8000.

Máy hoàn toàn mới chưa có dữ liệu thì tự tạo `.env` với các khóa: `GEMINI_API_KEY`,
`FB_PAGE_ID`, `FB_PAGE_TOKEN`, `BRAND_INFO` (xem bảng biến môi trường trong `docs/BAO_CAO.md`).
Lần đầu mở web trên chính máy đó để tạo quản trị viên.

Truy cập từ xa: dùng ngrok (`tunnel_ngrok.bat`, hướng dẫn trong `docs/CHAY_BANG_NGROK.md`)
hoặc Cloudflare Tunnel (`docs/TRIEN_KHAI.md`).

## Test

`runtime\python\python.exe -m unittest`

## Lưu ý

- `.env`, `data\`, `runtime\`, `backups\` không nằm trong git. Repo đang công khai, đừng commit chúng.
- Chỉ để MỘT máy chạy server với cùng Page token. Hai máy cùng chạy thì agent trả lời khách hai lần.
