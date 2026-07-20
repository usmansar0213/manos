# Panduan Deployment Cloud Manos (Google Cloud Run)

Dokumen ini mengikuti pola deployment yang sama dengan referensi Anda, disesuaikan untuk backend Manos di folder `backend/`.

## File Deployment yang Disiapkan

| File | Fungsi |
|---|---|
| `backend/Dockerfile` | Build image Python 3.11 dan menjalankan FastAPI via Uvicorn di port Cloud Run (`$PORT`). |
| `backend/.dockerignore` | Mengecualikan cache, env lokal, data lokal, dan artefak dev dari Docker build. |
| `backend/.gcloudignore` | Mengecualikan file lokal saat source deploy ke Cloud Run. |
| `backend/deploy_cloud.bat` | Script deploy Windows untuk Cloud Run. |

Catatan penting: Manos saat ini masih memakai penyimpanan lokal (SQLite + cache webhook/file) berbasis `MANOS_DATA_DIR`. Di Cloud Run path ini diarahkan ke `/tmp/manos/data`, sehingga data bisa hilang saat instance restart/redeploy. Untuk produksi, pindahkan persistence ke layanan managed (Cloud SQL + Cloud Storage).

## Prasyarat

1. Google Cloud CLI sudah terpasang.
2. Sudah login:

```powershell
gcloud auth login
gcloud auth application-default login
```

3. Project memiliki izin untuk Cloud Run, Cloud Build, Artifact Registry, Vertex AI.
4. Jika memakai service account eksplisit, beri role `roles/aiplatform.user`.

## Deploy Cepat (Windows)

Dari folder `backend/`:

```bat
deploy_cloud.bat PROJECT_ID asia-southeast2 manos-backend https://domain-frontend-anda
```

Contoh:

```bat
deploy_cloud.bat my-gcp-project asia-southeast2 manos-backend https://manos-frontend.web.app
```

Script akan:

1. Menjalankan compile check Python.
2. Set project aktif gcloud.
3. Enable API: Cloud Run, Cloud Build, Artifact Registry, Vertex AI.
4. Deploy service Cloud Run dengan env vars berikut:
   - `MANOS_DATA_DIR=/tmp/manos/data`
   - `ALLOWED_ORIGIN=<frontend origin>`
   - `GOOGLE_CLOUD_PROJECT=<PROJECT_ID>`
   - `GOOGLE_CLOUD_LOCATION=asia-southeast1` (default script)
   - `GEMINI_MODEL=gemini-2.5-flash` (default script)
5. Membatasi `--max-instances 1` untuk mengurangi risiko inkonsistensi selama masih memakai storage lokal container.

## Deploy Manual

```powershell
cd backend

python -m py_compile run.py app/main.py app/config.py app/openai_client.py app/whatsapp_client.py

gcloud config set project PROJECT_ID

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com --project PROJECT_ID

gcloud run deploy manos-backend `
  --source . `
  --project PROJECT_ID `
  --platform managed `
  --region asia-southeast2 `
  --allow-unauthenticated `
  --memory 1Gi `
  --cpu 1 `
  --timeout 900 `
  --max-instances 1 `
  --set-env-vars "MANOS_DATA_DIR=/tmp/manos/data,ALLOWED_ORIGIN=https://domain-frontend-anda,GOOGLE_CLOUD_PROJECT=PROJECT_ID,GOOGLE_CLOUD_LOCATION=asia-southeast1,GEMINI_MODEL=gemini-2.5-flash"
```

Jika ingin memakai service account tertentu, tambahkan:

```powershell
--service-account SERVICE_ACCOUNT_EMAIL
```

## Setelah Deploy

1. Buka Cloud Run service > Variables & Secrets.
2. Isi env sensitif di sana (jangan commit ke repo):
   - `OPENAI_API_KEY`
   - `MANOS_API_TOKEN` (opsional, disarankan jika backend publik)
   - `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`
   - `QWEN_API_KEY` (jika dipakai)
3. Pastikan frontend mengarah ke URL backend Cloud Run (`VITE_API_BASE_URL`).
4. Jika memakai `MANOS_API_TOKEN`, isi juga `VITE_API_TOKEN` di frontend dengan token yang sama.

## Batasan Prototype di Cloud Run

Konfigurasi ini dibuat agar cepat live untuk demo/lomba. Untuk produksi:

1. Pindahkan SQLite ke Cloud SQL.
2. Pindahkan file/attachment ke Cloud Storage.
3. Hindari `--allow-unauthenticated` jika app private.
4. Tambahkan domain, monitoring, alerting, dan backup.
