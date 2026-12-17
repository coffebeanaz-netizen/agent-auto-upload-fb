@echo off
rem Chạy KHOIARC Studio liên tục: tự mở lại sau 10 giây nếu bị lỗi hoặc tắt.
rem Dùng cho Task Scheduler (chạy khi khởi động máy). Chỉ nhận kết nối từ chính máy này;
rem người ngoài truy cập qua Cloudflare Tunnel.
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
set PY=runtime\python\python.exe
if not exist %PY% set PY=python
:loop
echo [%date% %time%] Khoi dong KHOIARC Studio >> data\server.log
%PY% -m autopost web --host 127.0.0.1 --port 8000 >> data\server.log 2>&1
echo [%date% %time%] Server dung, mo lai sau 10 giay >> data\server.log
timeout /t 10 /nobreak >nul
goto loop
