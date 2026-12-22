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

$DependencyCheck = @'
import sys
try:
    import uvicorn, pymysql, playwright, psutil
except ImportError:
    sys.exit(1)
'@
& $BackendPython -c $DependencyCheck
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

$UseRealModels = (Read-Host "Install and use Whisper Small + TranslateGemma 4B? [y/N]") -match "^(y|yes)$"
$OllamaProcess = $null
if ($UseRealModels) {
    $Ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $Ollama) {
        throw "Ollama is missing. Install Ollama and whisper-cli, then run start.ps1 again."
    }
    if (-not (Get-Command whisper-cli -ErrorAction SilentlyContinue)) {
        throw "whisper-cli is missing. Install whisper.cpp and ensure whisper-cli is in PATH, then run start.ps1 again."
    }

    Push-Location "backend"
    try {
        $DataDirectory = & $BackendPython -c "from app.config import get_settings; print(get_settings().data_dir.resolve())"
        if ($LASTEXITCODE -ne 0) { throw "Could not read the configured data directory." }
    } finally {
        Pop-Location
    }
    $ModelDirectory = Join-Path $DataDirectory "models"
    $OllamaModels = Join-Path $ModelDirectory "ollama"
    New-Item -ItemType Directory -Force -Path $OllamaModels | Out-Null
    $env:OLLAMA_HOST = "127.0.0.1:8081"
    $env:OLLAMA_MODELS = $OllamaModels
    $env:OLLAMA_NO_CLOUD = "1"
    $env:OLLAMA_NOPRUNE = "1"

    $OllamaUrl = "http://127.0.0.1:8081"
    $env:LLM_BASE_URL = "$OllamaUrl/v1"
    $OllamaReady = $false
    try {
        $null = Invoke-RestMethod -Uri "$OllamaUrl/api/version" -TimeoutSec 2
        $OllamaReady = $true
    } catch [System.Net.WebException] {
        $OllamaReady = $false
    }
    if (-not $OllamaReady) {
        $PortInUse = Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue
        if ($PortInUse) { throw "Port 8081 is in use but is not a reachable Ollama server." }

        $OllamaLog = Join-Path $ModelDirectory "ollama.stdout.log"
        $OllamaErrorLog = Join-Path $ModelDirectory "ollama.stderr.log"
        $OllamaProcess = Start-Process -FilePath $Ollama.Source -ArgumentList "serve" -PassThru `
            -WindowStyle Hidden -RedirectStandardOutput $OllamaLog -RedirectStandardError $OllamaErrorLog
        for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
            if ($OllamaProcess.HasExited) {
                throw "Ollama failed to start. Check $OllamaErrorLog."
            }
            try {
                $null = Invoke-RestMethod -Uri "$OllamaUrl/api/version" -TimeoutSec 2
                $OllamaReady = $true
                break
            } catch [System.Net.WebException] {
                Start-Sleep -Seconds 1
            }
        }
        if (-not $OllamaReady) {
            Stop-Process -Id $OllamaProcess.Id
            throw "Ollama did not become ready. Check $OllamaErrorLog."
        }
    }

    Push-Location "backend"
    try {
        $InstallModels = @'
from app.config import get_settings
from app.model_manager import CATALOG, ModelManager

manager = ModelManager(get_settings())
try:
    for model_id in ("whisper-small", "gemma-4b"):
        model = CATALOG[model_id]
        tags, error = manager.tags() if model.stage == "translate" else ({}, None)
        if error:
            raise RuntimeError(error)
        if manager.fingerprint(model, tags):
            print(f"{model.label} is already installed.")
            continue
        print(f"Installing {model.label}...")
        manager.install(model)
        tags, error = manager.tags() if model.stage == "translate" else ({}, None)
        if error or not manager.fingerprint(model, tags):
            raise RuntimeError(error or f"Could not verify {model.label}.")
finally:
    manager.close()
'@
        & $BackendPython -c $InstallModels
        if ($LASTEXITCODE -ne 0) { throw "Model installation failed." }
    } catch {
        if ($OllamaProcess -and -not $OllamaProcess.HasExited) {
            Stop-Process -Id $OllamaProcess.Id
        }
        throw
    } finally {
        Pop-Location
    }

    $env:ASR_BACKEND = "whisper"
    $env:WHISPER_MODEL_PATH = Join-Path $ModelDirectory "ggml-small.bin"
    $env:TRANSLATE_BACKEND = "translategemma"
    $env:LLM_BASE_URL = "$OllamaUrl/v1"
} else {
    Write-Host "Using the configured backends from backend/.env."
}

$AppHost = if ($env:APP_HOST) { $env:APP_HOST } else { "0.0.0.0" }
$AppPort = if ($env:APP_PORT) { $env:APP_PORT } else { "8000" }
Write-Host "App ready at http://127.0.0.1:$AppPort (Ctrl+C to stop)."
Push-Location "backend"
try {
    & $BackendPython -m uvicorn app.main:app_factory --factory --host $AppHost --port $AppPort
    if ($LASTEXITCODE -ne 0) { throw "The application exited with an error." }
} finally {
    if ($OllamaProcess -and -not $OllamaProcess.HasExited) {
        Stop-Process -Id $OllamaProcess.Id
    }
    Pop-Location
}
