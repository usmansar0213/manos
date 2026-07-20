@echo off
setlocal

set "ROOT_DIR=%~dp0"
set "BRIDGE_DIR=%ROOT_DIR%vscode-bridge"
set "BRIDGE_URL=http://127.0.0.1:8787/status"
set "STANDALONE_BRIDGE=%BRIDGE_DIR%\standalone-server.js"
set "CODE_CMD="

if not exist "%BRIDGE_DIR%\extension.js" (
  echo [ERROR] Folder VS Code Bridge tidak ditemukan:
  echo %BRIDGE_DIR%
  pause
  exit /b 1
)

call :check_extension_bridge_status
if not errorlevel 1 (
  echo ManOs VS Code extension bridge sudah aktif:
  echo %BRIDGE_URL%
  exit /b 0
)

echo Launching ManOs VS Code extension bridge...
echo.

call :stop_non_extension_bridge
call :resolve_code_cmd
if not errorlevel 1 (
  echo Membuka VS Code dengan extension bridge dari:
  echo %BRIDGE_DIR%
  start "ManOs VS Code Bridge Host" /min "%CODE_CMD%" --new-window --extensionDevelopmentPath="%BRIDGE_DIR%" "%ROOT_DIR%"
  echo Menunggu VS Code extension bridge aktif di %BRIDGE_URL% ...
  echo.

  for /L %%I in (1,1,18) do (
    call :check_extension_bridge_status
    if not errorlevel 1 (
      echo VS Code extension bridge aktif.
      echo %BRIDGE_URL%
      exit /b 0
    )
    timeout /t 1 /nobreak >nul
  )
)

echo [WARNING] VS Code extension bridge belum aktif. Menyalakan standalone bridge sebagai fallback file/workspace.
echo.

if not exist "%STANDALONE_BRIDGE%" (
  echo [ERROR] Standalone bridge tidak ditemukan:
  echo %STANDALONE_BRIDGE%
  echo Untuk VS Code Agent/Copilot penuh, buka folder %BRIDGE_DIR% di VS Code lalu jalankan Extension Development Host.
  exit /b 1
)

start "ManOs Standalone VS Code Bridge" /min node "%STANDALONE_BRIDGE%"
for /L %%I in (1,1,10) do (
  call :check_any_bridge_status
  if not errorlevel 1 (
    echo Standalone bridge aktif. VS Code Agent/Copilot belum tersambung.
    echo %BRIDGE_URL%
    exit /b 0
  )
  timeout /t 1 /nobreak >nul
)

echo [ERROR] VS Code Bridge belum merespons di %BRIDGE_URL%.
echo Pastikan Node.js dan VS Code tersedia. Untuk VS Code Agent/Copilot penuh, jalankan Extension Development Host dengan F5.
exit /b 1

:check_extension_bridge_status
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%BRIDGE_URL%' -TimeoutSec 1; if ($r.ok -eq $true -and $r.bridge -eq 'manos-vscode-bridge' -and $r.mode -ne 'standalone') { exit 0 } } catch { }; exit 1" >nul 2>nul
exit /b %errorlevel%

:check_any_bridge_status
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%BRIDGE_URL%' -TimeoutSec 1; if ($r.ok -eq $true) { exit 0 } } catch { }; exit 1" >nul 2>nul
exit /b %errorlevel%

:stop_non_extension_bridge
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$isExtension = $false;" ^
  "try { $r = Invoke-RestMethod -Uri '%BRIDGE_URL%' -TimeoutSec 2; $isExtension = ($r.ok -eq $true -and $r.bridge -eq 'manos-vscode-bridge' -and $r.mode -ne 'standalone') } catch { };" ^
  "if (-not $isExtension) { $owners = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($owner in $owners) { Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue } }" >nul 2>nul
exit /b 0

:resolve_code_cmd
if exist "%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" (
  set "CODE_CMD=%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"
  exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd" (
  set "CODE_CMD=%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd"
  exit /b 0
)
echo [WARNING] VS Code executable tidak ditemukan.
exit /b 1
