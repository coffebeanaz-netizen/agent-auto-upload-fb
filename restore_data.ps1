# Khôi phục dữ liệu (thư mục data\ và file .env) từ file sao lưu do backup_data.bat tạo trên máy cũ.
# Cách dùng: kéo file khoiarc-YYYYMMDD-HHMM.zip thả vào restore_data.bat, hoặc chạy: restore_data.bat duong\dan\file.zip
param([string]$Zip)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not $Zip) {
    $Zip = Get-ChildItem "backups\khoiarc-*.zip" -ErrorAction SilentlyContinue | Sort-Object Name -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $Zip -or -not (Test-Path $Zip)) { throw "Khong tim thay file sao luu. Keo file .zip tha vao restore_data.bat." }

$tmp = Join-Path $env:TEMP ("khoiarc-restore-" + [guid]::NewGuid().ToString("N"))
Expand-Archive $Zip -DestinationPath $tmp -Force
try {
    if (-not (Test-Path (Join-Path $tmp "data"))) { throw "File nay khong phai ban sao luu KHOIARC (khong co thu muc data)." }
    # Giữ lại bản hiện có (nếu có) thay vì ghi đè mất dữ liệu.
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    if (Test-Path "data") { Rename-Item "data" "data.truoc-khoi-phuc-$stamp"; Write-Host "Da doi ten data cu thanh data.truoc-khoi-phuc-$stamp" }
    if ((Test-Path ".env") -and (Test-Path (Join-Path $tmp ".env"))) { Rename-Item ".env" ".env.truoc-khoi-phuc-$stamp" }
    Move-Item (Join-Path $tmp "data") "data"
    if (Test-Path (Join-Path $tmp ".env")) { Move-Item (Join-Path $tmp ".env") ".env" }
    Write-Host "Da khoi phuc tu $Zip" -ForegroundColor Green
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
