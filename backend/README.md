# Backend ManOs — GPT-5.6, Gemini via Vertex AI, VS Code Agent

Backend kecil (FastAPI) yang menjalankan reasoning Chief Agent. Tiga jalur
reasoning dicoba berurutan (lihat `app/turns/vscode_turns.py::_vscode_agent_turn`):
VS Code Agent/Copilot lokal → **GPT-5.6 (OpenAI)** → Gemini via Vertex AI.

## Cara tercepat: GPT-5.6 (cukup satu API key)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` dan isi `OPENAI_API_KEY` (lihat `app/openai_client.py`). Default
model lokal adalah `gpt-5.6-sol`, karena model generik `gpt-5.6` tidak
tersedia di akun yang diuji. Tidak perlu setup GCP project apa pun untuk
jalur ini.

Untuk voice narrator, backend memakai OpenAI TTS saja (tanpa fallback narrator
lokal/browser) agar karakter suara konsisten. Atur variabel ini di `.env`:

```env
OPENAI_TTS_MODEL=gpt-4o-mini-tts
OPENAI_TTS_VOICE=alloy
OPENAI_TTS_LANG=id-ID
```

## Opsional: Gemini via Vertex AI (jalur kedua)

- Python 3.10+
- Akses ke sebuah Google Cloud project dengan Vertex AI API aktif
  (`gcloud services enable aiplatform.googleapis.com`)
- Kredensial: baik lewat `gcloud auth application-default login` (ADC) atau
  service account JSON dengan role `roles/aiplatform.user`

Edit `.env` dan isi `GOOGLE_CLOUD_PROJECT` dengan project GCP yang benar.

**Perhatian:** `GEMINI_VERTEX_SETUP.md` yang Anda berikan menyebut dua
project berbeda (`chatbo-498407` dan `nanobananacomic-482111`) serta region
yang tidak konsisten (`us-central1` vs `asia-southeast1`) di beberapa
dokumen/config. Pastikan Anda mengisi project & region yang benar-benar
ingin dipakai untuk ManOs, bukan sekadar menyalin salah satu.

Login (jika memakai ADC):

```bash
gcloud auth application-default login
gcloud config set project ISI_PROJECT_ID_ANDA
```

## Menjalankan

```bash
uvicorn app.main:app --reload --port 8000
```

Cek status konfigurasi:

```bash
curl http://localhost:8000/api/health
```

Jika `gemini_configured` bernilai `false`, berarti `GOOGLE_CLOUD_PROJECT`
belum terisi di `.env`.

## Endpoint

### `POST /api/chat`

Body:

```json
{
  "message": "Balas email dari Direktur Utama soal RUPS",
  "tone": "formal",
  "context": {
    "emails": [{ "from": "...", "subject": "...", "preview": "..." }],
    "documents": [{ "name": "..." }],
    "calendar": [{ "title": "...", "start": "...", "end": "..." }]
  }
}
```

Response (contoh):

```json
{
  "capability": "Communication",
  "department": "communication",
  "agent": "Email Agent",
  "objectives": ["Memahami isi email terkait", "Menyusun draf balasan"],
  "tasks": ["Cari email terkait", "Baca isi email", "Susun draf balasan"],
  "actionType": "send_email",
  "resultText": "Saya sudah menyiapkan draf balasan untuk email dari Direktur Utama...",
  "memoryProposal": null,
  "aiSource": "gemini-vertex"
}
```

Jika Gemini/Vertex AI gagal dihubungi (belum dikonfigurasi, kredensial
salah, region/model tidak tersedia), endpoint tetap mengembalikan status
200 dengan `"aiSource": "fallback"` dan `resultText` berisi penjelasan
error — frontend akan menampilkan error backend.

## Skill Registry

Backend ManOs mengorganisasi kemampuan besar dalam `app/skills/`.
Registry awal tersedia di endpoint:

```text
GET /api/skills
```

Skill yang sudah terdaftar:

- `email` — Gmail, draf balasan, dan `send_email` setelah approval.
- `whatsapp` — status WhatsApp Cloud API dan inbox webhook lokal.
- `vscode` — VS Code Bridge, workspace, diagnostics, dan VS Code Agent.

Approval execution melewati registry:

```text
POST /api/approval/execute
```

Dengan pola ini, skill baru cukup menambahkan package di `app/skills/<nama>/`
dan mendaftarkannya di `app/skills/registry.py`.

## WhatsApp Business Cloud API

ManOs mendukung koneksi awal ke WhatsApp Business Cloud API dari Meta untuk
status koneksi dan membaca pesan yang masuk lewat webhook lokal.

Isi nilai berikut di `backend/.env`:

```env
WHATSAPP_ACCESS_TOKEN=ISI_TOKEN_META_ANDA
WHATSAPP_PHONE_NUMBER_ID=ISI_PHONE_NUMBER_ID
WHATSAPP_BUSINESS_ACCOUNT_ID=ISI_BUSINESS_ACCOUNT_ID
WHATSAPP_VERIFY_TOKEN=buat-token-verifikasi-sendiri
WHATSAPP_API_VERSION=v20.0
```

Untuk development lokal, expose backend dengan tunnel publik, misalnya:

```bash
ngrok http 8000
```

Di Meta Developers, set callback URL webhook ke:

```text
https://URL-NGROK-ANDA/api/whatsapp/webhook
```

Dan isi verify token sama persis dengan `WHATSAPP_VERIFY_TOKEN`.

Endpoint yang tersedia:

- `GET /api/whatsapp/status` — cek konfigurasi WhatsApp.
- `GET /api/whatsapp/messages` — lihat pesan WhatsApp yang sudah masuk lewat webhook.
- `GET /api/whatsapp/webhook` — verifikasi webhook Meta.
- `POST /api/whatsapp/webhook` — menerima event pesan masuk dari Meta.

Catatan penting: WhatsApp Cloud API tidak memberi akses ke histori chat lama.
ManOs hanya bisa membaca pesan yang masuk setelah webhook aktif dan berhasil
disimpan di `backend/data/whatsapp_messages.json`.

## Governance — kenapa Approval tetap aman

Sesuai Bagian 14.4 BRD (Consolidated Approval Policy), backend ini **tidak
pernah mengeksekusi aksi apa pun** (tidak mengirim email sungguhan, tidak
membuat event kalender sungguhan). Backend hanya mengembalikan rekomendasi
klasifikasi (`actionType`). Frontend (`src/lib/chiefAgent.js`,
`buildTurnFromAIResponse`) memvalidasi ulang `actionType` secara independen
terhadap daftar aksi wajib-approval sebelum menampilkan modal persetujuan —
jadi walau suatu saat model "lupa" menandai sebuah aksi sebagai berisiko,
kebijakan approval di sisi client tetap berlaku.

## Auth (opsional, disarankan begitu diakses dari lebih dari satu device)

Isi `MANOS_API_TOKEN` di `.env` untuk mewajibkan header
`Authorization: Bearer <token>` di semua endpoint kecuali `/api/health`
(lihat `app/main.py::enforce_api_token`). Isi `VITE_API_TOKEN` yang sama di
`manos-app/.env` (frontend). Kosong di kedua sisi = mode dev tanpa auth.

## Keterbatasan versi ini

- Auth di atas masih token bersama (bukan akun per-user) — cukup untuk demo
  desktop+mobile awal, belum untuk dipublikasikan ke internet umum.
- Jika backend atau integrasi nyata tidak tersedia, UI menampilkan error backend.
