$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
    [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path

$PythonLauncher = Get-Command py -ErrorAction SilentlyContinue
if ($PythonLauncher) {
    $PythonExe = $PythonLauncher.Source
    $PythonArgs = @("-3")
} else {
    $PythonLauncher = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonLauncher) {
        throw "Python 3.11+ not found. Install Python and try again."
    }
    $PythonExe = $PythonLauncher.Source
    $PythonArgs = @()
}

$Npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $Npm) {
    throw "npm not found. Install Node.js LTS and try again."
}
$NpmExe = $Npm.Source
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw "ffmpeg not found in PATH. Install FFmpeg and try again."
}

& $PythonExe @PythonArgs -c "import sys; sys.exit(sys.version_info < (3, 11))"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 or newer is required."
}

if (-not (Test-Path "backend/.env")) {
    Copy-Item "backend/.env.example" "backend/.env"
    Write-Host "Created backend/.env. Configure MySQL in this file before running again."
    throw "backend/.env is not configured."
}

$BackendPython = Join-Path $Root "backend/.venv/Scripts/python.exe"
if (-not (Test-Path $BackendPython)) {
    & $PythonExe @PythonArgs -m venv "backend/.venv"
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python virtual environment." }
}

& $BackendPython -c "import uvicorn, pymysql" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $BackendPython -m pip install -r "backend/requirements.txt"
    if ($LASTEXITCODE -ne 0) { throw "Failed to install Python dependencies." }
}

if (-not (Test-Path "frontend/node_modules/.bin/vite.cmd")) {
    & $NpmExe --prefix frontend ci
    if ($LASTEXITCODE -ne 0) { throw "Failed to install frontend dependencies." }
}

& $NpmExe --prefix frontend run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }

$AppHost = if ($env:APP_HOST) { $env:APP_HOST } else { "0.0.0.0" }
$AppPort = if ($env:APP_PORT) { $env:APP_PORT } else { "8000" }
Write-Host "App ready at http://127.0.0.1:$AppPort (Ctrl+C to stop)."
Push-Location "backend"
try {
    & $BackendPython -m uvicorn app.main:app_factory --factory --host $AppHost --port $AppPort
    if ($LASTEXITCODE -ne 0) { throw "The application exited with an error." }
} finally {
    Pop-Location
}
