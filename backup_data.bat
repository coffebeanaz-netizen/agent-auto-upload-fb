@echo off
rem Sao lưu data\ và .env thành file zip trong thư mục backups\, giữ 30 bản gần nhất.
rem Nên chép thư mục backups\ sang Google Drive hoặc ổ khác định kỳ.
cd /d "%~dp0"
if not exist backups mkdir backups
powershell -NoProfile -Command ^
  "$name = 'backups\khoiarc-' + (Get-Date -Format 'yyyyMMdd-HHmm') + '.zip';" ^
  "Compress-Archive -Path 'data', '.env' -DestinationPath $name -Force;" ^
  "Get-ChildItem backups\khoiarc-*.zip | Sort-Object Name -Descending | Select-Object -Skip 30 | Remove-Item;" ^
  "Write-Host ('Da sao luu: ' + $name)"
