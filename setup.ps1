# Cài môi trường chạy KHOIARC Studio trên máy Windows mới (sau khi git clone / git pull).
# Tải về thư mục runtime\ (không lên git): Python 3.12.8 bản nhúng, Pillow, pypdfium2, ffmpeg.
# Mọi file tải về đều được kiểm tra mã băm SHA-256 trước khi dùng. Chạy lại nhiều lần không sao.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $PSScriptRoot

$runtime = Join-Path $PSScriptRoot "runtime"
$py = Join-Path $runtime "python"
$tmp = Join-Path $env:TEMP ("khoiarc-setup-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $tmp | Out-Null

function Get-Checked($url, $file, $sha256) {
    Write-Host "  Tai $url"
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        # curl hiện % và tốc độ, tự thử lại và tải tiếp phần dở khi mạng chập chờn.
        & $curl.Source -L --fail --retry 5 --retry-delay 3 -C - --progress-bar -o $file $url
        if ($LASTEXITCODE -ne 0) { throw "Tai that bai: $url" }
    } else {
        Invoke-WebRequest -Uri $url -OutFile $file -UseBasicParsing
    }
    $actual = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $sha256.ToLower()) {
        Remove-Item $file -Force
        throw "Ma bam khong khop voi $url (file co the bi hong hoac bi thay doi). Dung cai dat."
    }
}

try {
    # 1. Python 3.12.8 bản nhúng (embeddable) của python.org
    if (Test-Path (Join-Path $py "python.exe")) {
        Write-Host "[1/4] Python da co, bo qua."
    } else {
        Write-Host "[1/4] Cai Python 3.12.8..."
        $zip = Join-Path $tmp "python.zip"
        Get-Checked "https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip" $zip `
            "8d3f33be9eb810f23c102f08475af2854e50484b8e4e06275e937be61ce3d2fb"
        Expand-Archive $zip -DestinationPath $py -Force
    }
    # File _pth: chỉ dùng thư viện trong runtime (tránh xung đột với Python khác cài trên máy)
    # và cho phép import thư mục dự án (..\..).
    Set-Content -Path (Join-Path $py "python312._pth") -Encoding ASCII -Value @(
        "python312.zip", ".", "Lib", "Lib\site-packages", "..\..", "import site")
    $site = Join-Path $py "Lib\site-packages"
    New-Item -ItemType Directory -Force $site | Out-Null

    # 2. Thư viện: tải wheel từ PyPI, kiểm tra mã băm PyPI công bố, giải nén thẳng (không cần pip)
    Write-Host "[2/4] Cai thu vien Pillow, pypdfium2..."
    foreach ($pkg in @(@("pillow", "13.0.0", "cp312-cp312-win_amd64"), @("pypdfium2", "5.15.2", "py3-none-win_amd64"))) {
        $name, $version, $tag = $pkg
        if (Test-Path (Join-Path $site "$name-$version.dist-info")) { Write-Host "  $name $version da co."; continue }
        $info = Invoke-RestMethod "https://pypi.org/pypi/$name/$version/json"
        $wheel = $info.urls | Where-Object { $_.filename -like "*$tag.whl" } | Select-Object -First 1
        if (-not $wheel) { throw "Khong tim thay ban $name $version cho Windows 64-bit." }
        $file = Join-Path $tmp $wheel.filename
        Get-Checked $wheel.url $file $wheel.digests.sha256
        Copy-Item $file "$file.zip"
        Expand-Archive "$file.zip" -DestinationPath $site -Force
    }

    # 3. ffmpeg (dựng video Reels): bản dựng được ffmpeg.org giới thiệu (BtbN trên GitHub, dự phòng gyan.dev)
    $ff = Join-Path $runtime "ffmpeg"
    if (Test-Path (Join-Path $ff "ffmpeg.exe")) {
        Write-Host "[3/4] ffmpeg da co, bo qua."
    } else {
        Write-Host "[3/4] Cai ffmpeg (khoang 120 MB)..."
        $zip = Join-Path $tmp "ffmpeg.zip"
        try {
            # Nguồn chính: bản dựng BtbN trên GitHub (CDN nhanh). Mã băm lấy từ checksums.sha256 cùng bản phát hành.
            $rel = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
            $name = "ffmpeg-n9.1-latest-win64-gpl-9.1.zip"
            $sums = (Invoke-WebRequest "$rel/checksums.sha256" -UseBasicParsing).Content
            if ($sums -is [byte[]]) { $sums = [Text.Encoding]::ASCII.GetString($sums) }
            $line = ($sums -split "`n") | Where-Object { $_ -match [regex]::Escape($name) } | Select-Object -First 1
            if (-not $line) { throw "Khong thay $name trong checksums" }
            Get-Checked "$rel/$name" $zip ($line.Trim() -split "\s+")[0]
        } catch {
            # Dự phòng: gyan.dev (chậm hơn nhiều).
            Write-Host "  GitHub loi ($($_.Exception.Message)), chuyen sang gyan.dev..." -ForegroundColor Yellow
            Remove-Item $zip -Force -ErrorAction SilentlyContinue
            $base = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
            $sha = (Invoke-WebRequest "$base.sha256" -UseBasicParsing).Content.ToString().Trim().Split(" ")[0]
            Get-Checked $base $zip $sha
        }
        Expand-Archive $zip -DestinationPath (Join-Path $tmp "ff") -Force
        New-Item -ItemType Directory -Force $ff | Out-Null
        $bin = Get-ChildItem (Join-Path $tmp "ff") -Recurse -Filter ffmpeg.exe | Select-Object -First 1
        Copy-Item (Join-Path $bin.DirectoryName "ffmpeg.exe"), (Join-Path $bin.DirectoryName "ffprobe.exe") $ff
        Copy-Item (Join-Path $bin.Directory.Parent.FullName "LICENSE") $ff -ErrorAction SilentlyContinue
    }

    # 4. Kiểm tra: chạy bộ test
    Write-Host "[4/4] Chay kiem thu..."
    $env:PYTHONUTF8 = "1"
    $ErrorActionPreference = "Continue"
    $out = & cmd /c "`"$(Join-Path $py 'python.exe')`" -m unittest -q 2>&1"
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    $out | Select-Object -Last 3 | ForEach-Object { Write-Host $_ }
    if ($code -ne 0) { throw "Kiem thu that bai, xem loi ben tren." }

    Write-Host ""
    Write-Host "Cai dat xong." -ForegroundColor Green
    if (-not (Test-Path ".env")) { Write-Host "Chua co file .env: chay restore_data.bat voi file sao luu tu may cu." -ForegroundColor Yellow }
    if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
        Write-Host "Chua co cloudflared (can de truy cap tu xa): winget install Cloudflare.cloudflared" -ForegroundColor Yellow
    }
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
