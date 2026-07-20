@echo off
setlocal EnableExtensions

set "ROOT=%~dp0"
if not defined MANOS_BACKEND_PORT set "MANOS_BACKEND_PORT=8001"
set "BACKEND_DIR=%ROOT%backend"
set "BACKEND_PY=%BACKEND_DIR%\.venv\Scripts\python.exe"
set "FRONTEND_VITE=%ROOT%node_modules\.bin\vite.cmd"
set "BACKEND_URL=http://127.0.0.1:%MANOS_BACKEND_PORT%"
set "FRONTEND_URL=http://127.0.0.1:5173"
set "VSCODE_BRIDGE_URL=http://127.0.0.1:8787"
set "VSCODE_BRIDGE_LAUNCHER=%ROOT%launch-vscode-bridge.bat"

if /I "%~1"=="--help" goto help
if /I "%~1"=="/h" goto help
if /I "%~1"=="-h" goto help

echo.
echo ManOs local deploy
echo ==================
echo Root: %ROOT%
echo.

call :check_prerequisites
if errorlevel 1 exit /b 1

if /I "%~1"=="--check" (
    echo.
    echo Check selesai. Semua prasyarat utama tersedia.
    exit /b 0
)

call :prepare_frontend
if errorlevel 1 exit /b 1

call :prepare_backend
if errorlevel 1 exit /b 1

call :sync_frontend_env
if errorlevel 1 exit /b 1

echo Membersihkan proses lama pada port target ...
call :stop_port_process %MANOS_BACKEND_PORT%
call :stop_port_process 5173

echo.
echo Menjalankan backend di %BACKEND_URL% ...
call :is_port_listening %MANOS_BACKEND_PORT%
if errorlevel 1 (
    start "ManOs Backend" /D "%BACKEND_DIR%" cmd /k ""%BACKEND_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port %MANOS_BACKEND_PORT%"
) else (
    echo Backend sudah aktif di %BACKEND_URL%, tidak membuka proses baru.
)

echo Menjalankan frontend di %FRONTEND_URL% ...
call :is_port_listening 5173
if errorlevel 1 (
    start "ManOs Frontend" /D "%ROOT%" cmd /k "set VITE_API_BASE_URL=%BACKEND_URL%&& "%FRONTEND_VITE%" --host 127.0.0.1"
) else (
    echo Frontend sudah aktif di %FRONTEND_URL%, tidak membuka proses baru.
)

if exist "%VSCODE_BRIDGE_LAUNCHER%" (
    echo Memastikan VS Code extension bridge ...
    call "%VSCODE_BRIDGE_LAUNCHER%"
    if errorlevel 1 (
        echo WARNING: VS Code Bridge belum aktif. Jalankan launch-vscode-bridge.bat manual jika perlu.
    )
) else (
    echo WARNING: VS Code Bridge launcher tidak ditemukan: %VSCODE_BRIDGE_LAUNCHER%
)

echo.
echo Menunggu service siap ...
call :wait_http "%BACKEND_URL%/api/health" 20
if errorlevel 1 (
    echo ERROR: Backend belum sehat di %BACKEND_URL%/api/health.
    exit /b 1
)
call :wait_http "%FRONTEND_URL%" 20
if errorlevel 1 (
    echo ERROR: Frontend belum sehat di %FRONTEND_URL%.
    exit /b 1
)
call :check_cors_preflight
if errorlevel 1 (
    echo ERROR: CORS preflight backend gagal. Browser akan menampilkan Failed to fetch.
    exit /b 1
)
call :wait_http "%VSCODE_BRIDGE_URL%/status" 5
if errorlevel 1 (
    echo WARNING: VS Code Bridge belum sehat di %VSCODE_BRIDGE_URL%/status.
)

echo.
echo Selesai. Buka aplikasi di:
echo   %FRONTEND_URL%
echo.
echo Backend health check:
echo   %BACKEND_URL%/api/health
echo.
echo VS Code Bridge:
echo   %VSCODE_BRIDGE_URL%/status
echo   Jika belum aktif, jalankan ulang launch-vscode-bridge.bat.
echo.
exit /b 0

:check_prerequisites
where node >nul 2>nul
if errorlevel 1 (
    echo ERROR: Node.js belum tersedia di PATH. Install Node.js 18+ lalu jalankan ulang.
    exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
    echo ERROR: npm belum tersedia di PATH. Install Node.js 18+ lalu jalankan ulang.
    exit /b 1
)

if not exist "%BACKEND_PY%" (
    where python >nul 2>nul
    if errorlevel 1 (
        echo ERROR: Python tidak ditemukan dan backend\.venv belum ada.
        echo Install Python 3.10+ atau buat virtual environment backend terlebih dahulu.
        exit /b 1
    )
)

exit /b 0

:is_port_listening
powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue) { exit 0 } exit 1" >nul 2>nul
exit /b %errorlevel%

:stop_port_process
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$owners = Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique;" ^
  "foreach ($owner in $owners) { try { Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue } catch { } }" >nul 2>nul
exit /b 0

:prepare_frontend
if not exist "%ROOT%node_modules" (
    echo node_modules tidak ditemukan. Menjalankan npm install ...
    cd /d "%ROOT%"
    call npm install
    if errorlevel 1 (
        echo ERROR: npm install gagal.
        exit /b 1
    )
)

if not exist "%FRONTEND_VITE%" (
    echo ERROR: Vite executable tidak ditemukan di node_modules\.bin.
    echo Coba hapus node_modules lalu jalankan deploy-local.bat lagi.
    exit /b 1
)

exit /b 0

:prepare_backend
if not exist "%BACKEND_DIR%\.env" (
    if exist "%BACKEND_DIR%\.env.example" (
        echo backend\.env belum ada. Menyalin dari .env.example ...
        copy "%BACKEND_DIR%\.env.example" "%BACKEND_DIR%\.env" >nul
        echo Periksa backend\.env jika ingin memakai Gemini Vertex AI sungguhan.
    )
)

if not exist "%BACKEND_PY%" (
    echo backend\.venv tidak ditemukan. Membuat virtual environment ...
    cd /d "%BACKEND_DIR%"
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Gagal membuat backend\.venv.
        exit /b 1
    )
)

echo Memastikan dependency backend tersedia ...
cd /d "%BACKEND_DIR%"
"%BACKEND_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install backend gagal.
    exit /b 1
)

echo Memastikan browser Playwright tersedia untuk marketplace lookup ...
"%BACKEND_PY%" -m playwright install chromium
if errorlevel 1 (
    echo WARNING: Playwright Chromium gagal dipastikan. Fitur rekomendasi Tokopedia mungkin terbatas.
)

exit /b 0

:sync_frontend_env
echo Menyinkronkan frontend .env ke backend aktif ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%ROOT%';" ^
  "$frontendEnv = Join-Path $root '.env';" ^
  "$backendEnv = Join-Path $root 'backend\.env';" ^
  "$apiUrl = '%BACKEND_URL%';" ^
  "$backendToken = '';" ^
  "if (Test-Path $backendEnv) { foreach ($line in Get-Content $backendEnv) { if ($line -like 'MANOS_API_TOKEN=*') { $backendToken = $line.Substring('MANOS_API_TOKEN='.Length).Trim(); break } } }" ^
  "$lines = @();" ^
  "if (Test-Path $frontendEnv) { $lines = @(Get-Content $frontendEnv) }" ^
  "$seenBase = $false; $seenToken = $false; $out = @();" ^
  "foreach ($line in $lines) { if ($line -like 'VITE_API_BASE_URL=*') { $out += 'VITE_API_BASE_URL=' + $apiUrl; $seenBase = $true } elseif ($line -like 'VITE_API_TOKEN=*') { $out += 'VITE_API_TOKEN=' + $backendToken; $seenToken = $true } else { $out += $line } }" ^
  "if (-not $seenBase) { $out = @('VITE_API_BASE_URL=' + $apiUrl) + $out }" ^
  "if (-not $seenToken) { $out += 'VITE_API_TOKEN=' + $backendToken }" ^
  "Set-Content -Path $frontendEnv -Value $out -Encoding UTF8"
if errorlevel 1 (
    echo ERROR: Gagal menyinkronkan .env frontend.
    exit /b 1
)
exit /b 0

:wait_http
set "WAIT_URL=%~1"
set "WAIT_SECONDS=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$url = '%WAIT_URL%'; $deadline = (Get-Date).AddSeconds([int]'%WAIT_SECONDS%');" ^
  "while ((Get-Date) -lt $deadline) { try { $r = Invoke-WebRequest -Uri $url -TimeoutSec 2 -UseBasicParsing; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { exit 0 } } catch { Start-Sleep -Milliseconds 500 } } exit 1" >nul 2>nul
exit /b %errorlevel%

:check_cors_preflight
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$headers = @{ Origin = '%FRONTEND_URL%'; 'Access-Control-Request-Method' = 'POST'; 'Access-Control-Request-Headers' = 'authorization,content-type' };" ^
  "try { $r = Invoke-WebRequest -Uri '%BACKEND_URL%/api/chat' -Method Options -Headers $headers -TimeoutSec 5 -UseBasicParsing; if ($r.StatusCode -eq 200) { exit 0 } } catch { }; exit 1" >nul 2>nul
exit /b %errorlevel%

:help
echo ManOs local deploy launcher
echo.
echo Usage:
echo   deploy-local.bat          Start backend, frontend, and VS Code Bridge launcher locally
echo   deploy-local.bat --check  Check required tools only
echo   deploy-local.bat --help   Show this help
echo.
echo Environment:
echo   MANOS_BACKEND_PORT=8001   Override backend port if needed
echo.
exit /b 0
