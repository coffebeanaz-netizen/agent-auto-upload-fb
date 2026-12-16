@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
set PY=runtime\python\python.exe
if not exist %PY% set PY=python
%PY% -m autopost web %*
pause
