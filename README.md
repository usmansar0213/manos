# ManOs — Personal AI Operating System

Prototype web (React + Vite) yang mendemonstrasikan pengalaman inti ManOs
sesuai BRD: satu Chief Agent yang menerima tujuan dari pengguna, memilih
Capability & Department yang relevan, menampilkan dekomposisi Goal →
Objective → Task secara live, serta menerapkan Approval Policy sebelum
aksi berdampak eksternal dijalankan.

Semua aksi dan data berasal dari backend lokal serta integrasi nyata yang aktif.

Mode reasoning utama, dicoba berurutan (lihat `_vscode_agent_turn` di
`backend/app/turns/vscode_turns.py`):

1. **VS Code Agent/Copilot** — lewat `vscode-bridge/` untuk prompt dengan
   prefix seperti `vscode:` atau `copilot:`, atau kalau VS Code Bridge lagi aktif.
2. **GPT-5.6 (OpenAI)** — lewat `backend/app/openai_client.py` (default lokal:
   `gpt-5.6-sol`). Ini jalur reasoning cloud utama: cuma butuh
   `OPENAI_API_KEY` di `backend/.env`, tanpa setup project GCP apa pun, jadi
   paling mudah dites end-to-end.
3. **Gemini via Vertex AI** — lewat `backend/app/gemini_client.py`, mengikuti
   pola `GEMINI_VERTEX_SETUP.md`. Jalur kedua kalau GPT-5.6 belum dikonfigurasi.

Status sumber AI yang sedang aktif ditampilkan di visual core chat (badge
"GPT-5.6 · OpenAI", "Gemini · Vertex AI", atau "VS Code live").

## Menjalankan di komputer Anda

### 1. Frontend (wajib)

Butuh [Node.js](https://nodejs.org) versi 18 ke atas.

```bash
npm install
npm run dev
```

Lalu buka alamat yang muncul di terminal (biasanya `http://localhost:5173`).
Tanpa backend, aplikasi akan menampilkan error backend. Tidak ada fallback mock.

### 2. Backend (wajib untuk aksi nyata)

Lihat `backend/README.md` untuk detail lengkap. Ringkas:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # isi minimal OPENAI_API_KEY (paling cepat) atau GOOGLE_CLOUD_PROJECT
uvicorn app.main:app --reload --port 8000
```

Refresh halaman frontend setelah backend jalan.

### 3. VS Code Bridge (opsional, untuk menghubungkan ManOs ke VS Code)

ManOs dapat memakai extension lokal di `vscode-bridge/` sebagai jembatan ke VS Code.
Tahap awal bridge ini bersifat read-only: status, workspace aktif, diagnostics/error,
dan membuka file.

Cara menjalankan:

1. Buka folder `manos-app/vscode-bridge` di VS Code.
2. Tekan `F5` untuk menjalankan Extension Development Host.
3. Bridge akan aktif di `http://127.0.0.1:8787`.
4. Backend ManOs membaca URL ini dari `backend/.env`:

```env
VSCODE_BRIDGE_URL=http://127.0.0.1:8787
VSCODE_BRIDGE_TOKEN=
```

Setelah bridge aktif, coba tanya ManOs:

- "cek status vscode bridge"
- "workspace vscode yang aktif apa?"
- "cek error vscode"

## Yang bisa dicoba

- Ketik atau klik salah satu saran di bawah kotak chat, misalnya:
   - "buat list 5 email teratas" → membaca Gmail nyata lewat backend.
   - "buat draft jawaban email 5 ..." → membuat draf dari Gmail nyata dan
      menampilkan Approval sebelum aksi kirim.
   - "cek status vscode bridge" → membaca status VS Code Bridge.
   - "vscode: jelaskan workspace ini singkat" → mengirim prompt ke VS Code Agent/Copilot.
  - "Mulai sekarang selalu gunakan bahasa formal" → memicu Memory Capability,
    muncul tombol konfirmasi eksplisit sebelum tersimpan (sesuai FR-07 BRD).
- Panel kanan (tab **Context**) menampilkan Goal, Capability, Department,
  Agent, Objective, dan Task yang sedang diproses — representasi visual dari
  Bagian 3, 9, 12, dan 14 BRD.
- Tab **Memory** dan **Audit Log** menunjukkan apa yang tersimpan dan riwayat
  keputusan approval, sesuai Bagian 6.12 dan 11.13/14.4 BRD.
- Sidebar kiri menyorot AI Department (Bagian 7 BRD) yang sedang menangani
  permintaan Anda.

## Bagaimana ini terhubung ke BRD ManOs

| Bagian di BRD | Diwakili di kode |
|---|---|
| 3 — Cognitive Model | `backend/app/openai_client.py` (GPT-5.6), `backend/app/gemini_client.py`, `vscode-bridge/extension.js`, `chiefAgent.js` (`buildTurnFromAIResponse`) |
| 4/7/14 — Agent & Department | `Sidebar.jsx`, field `department`/`agent` pada setiap Goal |
| 9/12 — Goal & Task Model | `ContextPanel.jsx` (Objectives, Tasks) |
| 14.4 — Consolidated Approval Policy | `approvalPolicy.js`, `ApprovalModal.jsx`, `backend/app/gemini_client.py` |
| 6.12 — Memory Capability Contract | `MemoryPanel.jsx`, alur konfirmasi di `ChatPanel.jsx` |
| 11.13 — Audit Trail | `AuditLogPanel.jsx` |
| 17 — Interaction Experience & Persona | tone toggle (Formal/Santai) di Sidebar, tema visual |

## Langkah realistis berikutnya

Sesuai Bagian 16 (Scope, MVP & Roadmap) BRD:

1. Tambahkan eksekusi nyata untuk approval `send_email` setelah user menyetujui.
2. Tambahkan integrasi Google Calendar nyata untuk scheduling.
3. ~~Tambahkan penyimpanan persisten untuk Memory dan Audit Log~~ — selesai:
   keduanya sekarang tersimpan di SQLite (`memory_entries`/`audit_log_entries`
   di `backend/app/memory/conversation_store.py`) lewat endpoint
   `backend/app/routers/memory.py`, dan dimuat ulang otomatis oleh frontend
   saat mount (`useManosChat.js`). Tidak hilang lagi saat refresh.
4. ~~Tambahkan autentikasi pada endpoint backend~~ — selesai untuk versi
   minimal: token bearer opsional lewat `MANOS_API_TOKEN` (backend) /
   `VITE_API_TOKEN` (frontend), lihat `app/main.py::enforce_api_token`. Masih
   satu token bersama (bukan per-user), cukup untuk tahap desktop+mobile
   channel awal, tapi perlu ditingkatkan ke auth per-user sebelum publik.
5. Perluas VS Code Bridge untuk baca file, search, terminal command, dan patch
   dengan approval.
6. Bangun channel mobile yang terhubung ke backend/session yang sama dengan
   desktop (lihat `CATATAN_PROYEK.md` — dicatat sebagai requirement, belum
   diimplementasikan).
