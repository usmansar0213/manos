@echo off
setlocal EnableExtensions EnableDelayedExpansion

if "%~1"=="" goto :help

set "PROJECT_ID=%~1"
set "REGION=%~2"
set "SERVICE_NAME=%~3"
set "FRONTEND_ORIGIN=%~4"
set "GOOGLE_CLOUD_LOCATION=%~5"
set "GEMINI_MODEL=%~6"
set "SERVICE_ACCOUNT=%~7"

if "%REGION%"=="" set "REGION=asia-southeast2"
if "%SERVICE_NAME%"=="" set "SERVICE_NAME=manos-backend"
if "%FRONTEND_ORIGIN%"=="" set "FRONTEND_ORIGIN=*"
if "%GOOGLE_CLOUD_LOCATION%"=="" set "GOOGLE_CLOUD_LOCATION=asia-southeast1"
if "%GEMINI_MODEL%"=="" set "GEMINI_MODEL=gemini-2.5-flash"

echo [1/4] Menjalankan compile check Python ...
python -m py_compile run.py app\main.py app\config.py app\openai_client.py app\whatsapp_client.py
if errorlevel 1 (
  echo ERROR: Compile check gagal. Perbaiki error Python dulu.
  exit /b 1
)

echo [2/4] Menyiapkan project Google Cloud: %PROJECT_ID%
gcloud config set project %PROJECT_ID%
if errorlevel 1 (
  echo ERROR: Gagal set project gcloud ke %PROJECT_ID%.
  exit /b 1
)

echo [3/4] Mengaktifkan API yang dibutuhkan ...
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com --project %PROJECT_ID%
if errorlevel 1 (
  echo ERROR: Gagal enable API Google Cloud.
  exit /b 1
)

echo [4/4] Deploy Cloud Run service: %SERVICE_NAME% ...
set "ENV_VARS=MANOS_DATA_DIR=/tmp/manos/data,ALLOWED_ORIGIN=%FRONTEND_ORIGIN%,GOOGLE_CLOUD_PROJECT=%PROJECT_ID%,GOOGLE_CLOUD_LOCATION=%GOOGLE_CLOUD_LOCATION%,GEMINI_MODEL=%GEMINI_MODEL%"

if "%SERVICE_ACCOUNT%"=="" (
  gcloud run deploy %SERVICE_NAME% ^
    --source . ^
    --project %PROJECT_ID% ^
    --platform managed ^
    --region %REGION% ^
    --allow-unauthenticated ^
    --memory 1Gi ^
    --cpu 1 ^
    --timeout 900 ^
    --max-instances 1 ^
    --set-env-vars "%ENV_VARS%"
) else (
  gcloud run deploy %SERVICE_NAME% ^
    --source . ^
    --project %PROJECT_ID% ^
    --platform managed ^
    --region %REGION% ^
    --allow-unauthenticated ^
    --memory 1Gi ^
    --cpu 1 ^
    --timeout 900 ^
    --max-instances 1 ^
    --service-account %SERVICE_ACCOUNT% ^
    --set-env-vars "%ENV_VARS%"
)

if errorlevel 1 (
  echo ERROR: Deploy Cloud Run gagal.
  exit /b 1
)

echo.
echo Deploy selesai.
echo Langkah lanjut:
echo - Set secret env (OPENAI_API_KEY, WHATSAPP_ACCESS_TOKEN, dll) dari Cloud Run Console
echo - Jika FRONTEND_ORIGIN sempat '*', update ke domain frontend final agar CORS lebih aman
goto :eof

:help
echo.
echo Usage:
echo   deploy_cloud.bat PROJECT_ID [REGION] [SERVICE_NAME] [FRONTEND_ORIGIN] [GOOGLE_CLOUD_LOCATION] [GEMINI_MODEL] [SERVICE_ACCOUNT]
echo.
echo Example:
echo   deploy_cloud.bat my-gcp-project asia-southeast2 manos-backend https://myapp.web.app asia-southeast1 gemini-2.5-flash
exit /b 1
