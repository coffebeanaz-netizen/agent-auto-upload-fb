@echo off
rem Khoi phuc data\ va .env tu file sao luu. Keo file khoiarc-....zip tha vao file nay.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restore_data.ps1" "%~1"
pause
