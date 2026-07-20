// Klien untuk memanggil backend ManOs (FastAPI + GPT-5.6/Gemini/VS Code Bridge).
// Lihat backend/README.md untuk cara menjalankan backend secara lokal.
//
// Jika backend tidak dapat dihubungi, fungsi ini melempar error agar UI
// menampilkan masalah koneksi yang sebenarnya.

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const REQUEST_TIMEOUT_MS = 300000;

// Token bearer sederhana, dipasangkan dengan MANOS_API_TOKEN di backend/.env
// (lihat app/main.py::enforce_api_token). Kosong = backend jalan tanpa auth
// (mode dev lokal single-device); diisi = wajib disertakan di tiap request.
const API_TOKEN = import.meta.env.VITE_API_TOKEN || "";

function authHeaders(extra = {}) {
  return API_TOKEN ? { ...extra, Authorization: `Bearer ${API_TOKEN}` } : extra;
}

export async function askChiefAgentAI(message, tone, context, sessionId, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const abortFromCaller = () => controller.abort();

  if (options.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener("abort", abortFromCaller, { once: true });
  }

  try {
    const res = await fetch(`${API_BASE_URL}/api/chat`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ message, tone, context, sessionId }),
      signal: controller.signal,
    });

    if (!res.ok) {
      throw new Error(`Backend merespons status ${res.status}`);
    }

    return res.json();
  } finally {
    clearTimeout(timeout);
    if (options.signal) options.signal.removeEventListener("abort", abortFromCaller);
  }
}

export async function executeApprovedAction(actionType, payload) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const res = await fetch(`${API_BASE_URL}/api/approval/execute`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ actionType, payload }),
      signal: controller.signal,
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Backend merespons status ${res.status}`);
    }
    return data;
  } finally {
    clearTimeout(timeout);
  }
}

export async function uploadAttachment(sessionId, file) {
  const formData = new FormData();
  formData.append("sessionId", sessionId);
  formData.append("file", file);

  const res = await fetch(`${API_BASE_URL}/api/attachments`, {
    method: "POST",
    headers: authHeaders(),
    body: formData,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Backend merespons status ${res.status}`);
  }
  return data;
}

export async function transcribeAudio(audioBlob) {
  const formData = new FormData();
  formData.append("file", audioBlob, "voice-query.webm");

  const res = await fetch(`${API_BASE_URL}/api/stt`, {
    method: "POST",
    headers: authHeaders(),
    body: formData,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Backend merespons status ${res.status}`);
  }
  return data.text || "";
}

export async function getSkillRegistry() {
  const res = await fetch(`${API_BASE_URL}/api/skills`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) {
    throw new Error(`Backend merespons status ${res.status}`);
  }
  return res.json();
}

// Persistensi Long-Term Memory (BRD 6.12) & Audit Log (BRD 11.13/14.4) --
// sebelumnya kedua ini cuma React state dan hilang tiap refresh browser.
// Lihat backend/app/routers/memory.py.
export async function getMemory(sessionId) {
  const res = await fetch(`${API_BASE_URL}/api/memory?sessionId=${encodeURIComponent(sessionId)}`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) throw new Error(`Backend merespons status ${res.status}`);
  const data = await res.json();
  return data.memory || [];
}

export async function saveMemoryEntry(sessionId, label, value) {
  const res = await fetch(`${API_BASE_URL}/api/memory`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ sessionId, label, value }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Backend merespons status ${res.status}`);
  return data;
}

export async function getAuditLog(sessionId) {
  const res = await fetch(`${API_BASE_URL}/api/audit?sessionId=${encodeURIComponent(sessionId)}`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) throw new Error(`Backend merespons status ${res.status}`);
  const data = await res.json();
  return data.auditLog || [];
}

export async function saveAuditEntry(sessionId, status, detail) {
  const res = await fetch(`${API_BASE_URL}/api/audit`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ sessionId, status, detail }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Backend merespons status ${res.status}`);
  return data;
}

export async function checkBackendHealth() {
  try {
    const res = await fetch(`${API_BASE_URL}/api/health`, {
      headers: authHeaders(),
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return { reachable: false };
    const data = await res.json();
    return { reachable: true, ...data };
  } catch {
    return { reachable: false };
  }
}
