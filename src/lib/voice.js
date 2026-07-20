// Voice output via backend API (/api/tts) so narrator stays consistent.

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const API_TOKEN = import.meta.env.VITE_API_TOKEN || "";

let backendAudio = null;
let unlockedBackendAudio = null;
let backendAudioUrl = "";
const SILENT_WAV =
  "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBAAAAABAAEAESsAACJWAAACABAAZGF0YQQAAAAAAA==";

function authHeaders(extra = {}) {
  return API_TOKEN ? { ...extra, Authorization: `Bearer ${API_TOKEN}` } : extra;
}

export function isTTSSupported() {
  return typeof window !== "undefined" && typeof window.fetch === "function" && typeof window.Audio !== "undefined";
}

// Menghentikan ucapan yang sedang berjalan (dipanggil otomatis juga oleh
// speak() sebelum memulai ucapan baru, supaya tidak ada dua suara menumpuk).
export function stopSpeaking() {
  if (backendAudio) {
    backendAudio.pause();
    backendAudio.src = "";
    backendAudio = null;
  }
  if (backendAudioUrl) {
    URL.revokeObjectURL(backendAudioUrl);
    backendAudioUrl = "";
  }
  if (isTTSSupported()) {
    speechRequestId += 1;
    window.speechSynthesis.cancel();
  }
}

let speechRequestId = 0;
let voicesReadyPromise = null;

function waitForVoices(timeoutMs = 1200) {
  if (!isTTSSupported()) return Promise.resolve([]);

  const voices = window.speechSynthesis.getVoices();
  if (voices.length) return Promise.resolve(voices);
  if (voicesReadyPromise) return voicesReadyPromise;

  voicesReadyPromise = new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.speechSynthesis.removeEventListener?.("voiceschanged", finish);
      if (window.speechSynthesis.onvoiceschanged === finish) {
        window.speechSynthesis.onvoiceschanged = null;
      }
      resolve(window.speechSynthesis.getVoices());
    };

    window.speechSynthesis.addEventListener?.("voiceschanged", finish);
    window.speechSynthesis.onvoiceschanged = finish;
    window.setTimeout(finish, timeoutMs);
  }).finally(() => {
    voicesReadyPromise = null;
  });

  return voicesReadyPromise;
}

function getBestVoice(lang) {
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return null;

  const normalizedLang = lang.toLowerCase();
  const baseLang = normalizedLang.split("-")[0];
  const preferredEnglishNames = /\b(?:zira|aria|guy|jenny|david|mark|susan|hazel|george|heera|ravi|samantha|alex)\b/i;

  return (
    voices.find((voice) => voice.lang.toLowerCase() === normalizedLang) ||
    (baseLang === "en" ? voices.find((voice) => voice.lang.toLowerCase().startsWith("en-") && preferredEnglishNames.test(voice.name)) : null) ||
    voices.find((voice) => voice.lang.toLowerCase().startsWith(`${baseLang}-`)) ||
    voices.find((voice) => voice.default) ||
    voices[0]
  );
}

function textForSpeech(text) {
  return String(text || "")
    .replace(/```[\s\S]*?```/g, "blok kode")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/_([^_]+)_/g, "$1")
    .replace(/\[([^\]]+)\]\([^\)]+\)/g, "$1")
    .replace(/[#>]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function detectSpeechLang(text) {
  const value = textForSpeech(text).toLowerCase();
  const englishHits = value.match(/\b(?:what|who|where|when|why|how|is|are|am|can|could|would|should|do|does|did|your|you|my|me|name|schedule|email|message|please|thanks|thank|hello|hi|got|working|checking|moment|help|with|now|personal|assistant|laptop)\b/g) || [];
  const indonesianHits = value.match(/\b(?:apa|siapa|dimana|di mana|kapan|kenapa|bagaimana|bisa|kamu|anda|saya|aku|nama|jadwal|email|pesan|tolong|terima|kasih|halo|baik|siap|sebentar|bantu|dengan|sekarang)\b/g) || [];
  return englishHits.length >= Math.max(2, indonesianHits.length + 1) ? "en-US" : "id-ID";
}

function createUtterance(text, { lang }) {
  const utter = new SpeechSynthesisUtterance(textForSpeech(text));
  const voice = getBestVoice(lang);

  utter.lang = lang;
  utter.volume = 1;
  utter.rate = 1.03;
  utter.pitch = 0.95;
  if (voice) utter.voice = voice;

  return utter;
}

export function primeSpeechOutput(lang = "id-ID") {
  if (!unlockedBackendAudio) unlockedBackendAudio = new Audio();
  unlockedBackendAudio.volume = 0;
  unlockedBackendAudio.src = SILENT_WAV;
  unlockedBackendAudio.play().catch(() => {});

  if (!isTTSSupported()) return true;

  const utter = new SpeechSynthesisUtterance(".");
  const voice = getBestVoice(lang);

  utter.lang = lang;
  utter.volume = 0;
  utter.rate = 1;
  utter.pitch = 1;
  if (voice) utter.voice = voice;

  window.speechSynthesis.speak(utter);
  window.setTimeout(() => {
    window.speechSynthesis.cancel();
    window.speechSynthesis.resume();
  }, 0);
  return true;
}

// Mengucapkan teks. Selalu menggunakan backend /api/tts agar selalu memakai
// satu narrator dari API voice config.
export function speak(text, { lang = "id-ID", onStart, onEnd } = {}) {
  if (!text) return false;

  stopSpeaking();
  const requestId = ++speechRequestId;

  speakWithBackendAudio(text, {
    lang,
    requestId,
    onStart,
    onEnd,
    onFailure: () => {
      if (onEnd) onEnd();
    },
  });
  return true;
}

async function speakWithBackendAudio(text, { lang = detectSpeechLang(text), requestId = ++speechRequestId, onStart, onEnd, onFailure } = {}) {
  if (requestId !== speechRequestId) return;

  try {
    const response = await fetch(`${API_BASE_URL}/api/tts`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ text: textForSpeech(text), lang }),
    });
    if (!response.ok || requestId !== speechRequestId) throw new Error("Backend TTS is unavailable");

    const blob = await response.blob();
    if (requestId !== speechRequestId) return;
    const audioUrl = URL.createObjectURL(blob);
    if (backendAudioUrl) URL.revokeObjectURL(backendAudioUrl);
    backendAudioUrl = audioUrl;
    const audio = unlockedBackendAudio || new Audio();
    audio.pause();
    audio.src = audioUrl;
    audio.volume = 1;
    backendAudio = audio;
    audio.onended = () => {
      if (backendAudioUrl === audioUrl) {
        URL.revokeObjectURL(audioUrl);
        backendAudioUrl = "";
      }
      if (backendAudio === audio) backendAudio = null;
      if (onEnd) onEnd();
    };
    audio.onerror = () => {
      if (backendAudioUrl === audioUrl) {
        URL.revokeObjectURL(audioUrl);
        backendAudioUrl = "";
      }
      if (backendAudio === audio) backendAudio = null;
      if (onEnd) onEnd();
    };
    await audio.play();
    if (onStart) onStart();
  } catch {
    if (onFailure) {
      onFailure();
      return;
    }
    if (onEnd) onEnd();
  }
}
