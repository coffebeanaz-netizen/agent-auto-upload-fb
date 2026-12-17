@echo off
rem Mở nhanh một đường hầm Cloudflare để thử truy cập từ xa (không cần tài khoản, không cần tên miền).
rem Link dạng https://xxxx.trycloudflare.com sẽ hiện trong cửa sổ này và ĐỔI mỗi lần chạy.
rem Dùng lâu dài thì làm theo docs\TRIEN_KHAI.md, bước 3B (tên miền riêng).
where cloudflared >nul 2>&1 || (echo Chua cai cloudflared. Chay: winget install Cloudflare.cloudflared & pause & exit /b 1)
cloudflared tunnel --url http://127.0.0.1:8000
pause
