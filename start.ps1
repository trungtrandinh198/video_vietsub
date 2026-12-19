$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PythonLauncher) {
    $PythonExe = $PythonLauncher.Source
    $PythonArgs = @("-3")
} else {
    $PythonLauncher = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonLauncher) {
        throw "Không tìm thấy Python 3.11+. Hãy cài Python rồi chạy lại."
    }
    $PythonExe = $PythonLauncher.Source
    $PythonArgs = @()
}

$Npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $Npm) {
    throw "Không tìm thấy npm. Hãy cài Node.js LTS rồi chạy lại."
}
$NpmExe = $Npm.Source
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw "Không tìm thấy ffmpeg trong PATH. Hãy cài FFmpeg rồi chạy lại."
}

& $PythonExe @PythonArgs -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Dự án cần Python 3.11 trở lên."
}

if (-not (Test-Path "backend/.env")) {
    Copy-Item "backend/.env.example" "backend/.env"
    Write-Host "Đã tạo backend/.env. Hãy cấu hình MySQL trong file này trước khi chạy lại."
    throw "Chưa cấu hình backend/.env."
}

$BackendPython = Join-Path $Root "backend/.venv/Scripts/python.exe"
if (-not (Test-Path $BackendPython)) {
    & $PythonExe @PythonArgs -m venv "backend/.venv"
    if ($LASTEXITCODE -ne 0) { throw "Không tạo được môi trường Python." }
}

& $BackendPython -c "import uvicorn, pymysql" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $BackendPython -m pip install -r "backend/requirements.txt"
    if ($LASTEXITCODE -ne 0) { throw "Cài dependencies Python thất bại." }
}

if (-not (Test-Path "frontend/node_modules/.bin/vite.cmd")) {
    & $NpmExe --prefix frontend ci
    if ($LASTEXITCODE -ne 0) { throw "Cài dependencies frontend thất bại." }
}

& $NpmExe --prefix frontend run build
if ($LASTEXITCODE -ne 0) { throw "Build frontend thất bại." }

$AppHost = if ($env:APP_HOST) { $env:APP_HOST } else { "0.0.0.0" }
$AppPort = if ($env:APP_PORT) { $env:APP_PORT } else { "8000" }
Write-Host "Ứng dụng sẵn sàng tại http://127.0.0.1:$AppPort (Ctrl+C để dừng)."
Push-Location "backend"
try {
    & $BackendPython -m uvicorn app.main:app_factory --factory --host $AppHost --port $AppPort
    if ($LASTEXITCODE -ne 0) { throw "Ứng dụng dừng với lỗi." }
} finally {
    Pop-Location
}
