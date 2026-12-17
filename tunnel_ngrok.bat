@echo off
rem Mo duong ham ngrok voi dia chi CO DINH (mien phi) toi server KHOIARC o cong 8000.
rem Can lam 1 lan: tao tai khoan ngrok.com, chay "ngrok config add-authtoken <token>",
rem lay dia chi tai dashboard.ngrok.com/domains roi them dong NGROK_DOMAIN=xxx.ngrok-free.app vao .env
cd /d "%~dp0"
set NGROK=ngrok
where ngrok >nul 2>&1 || set NGROK=%LOCALAPPDATA%\Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe
if not "%NGROK%"=="ngrok" if not exist "%NGROK%" (echo Chua cai ngrok. Chay: winget install Ngrok.Ngrok & pause & exit /b 1)
set NGROK_DOMAIN=
for /f "usebackq tokens=1,* delims==" %%a in (".env") do if /i "%%a"=="NGROK_DOMAIN" set NGROK_DOMAIN=%%b
if "%NGROK_DOMAIN%"=="" (echo Chua co NGROK_DOMAIN trong .env, dung dia chi mac dinh cua tai khoan ngrok. & "%NGROK%" http http://127.0.0.1:8000 & pause & exit /b)
echo Dia chi truy cap: https://%NGROK_DOMAIN%
"%NGROK%" http --url=%NGROK_DOMAIN% http://127.0.0.1:8000
pause
