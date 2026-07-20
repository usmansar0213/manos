// Fast, local (no backend/LLM call) acknowledgment shown while ManOs is
// still working on the real answer -- gives the "Jarvis" feel of an
// assistant that immediately confirms it heard you, instead of a blank
// wait. Picked purely from keyword hints in the user's message, so it's
// cosmetic only: it never influences actual routing (that stays entirely
// backend-side in app/routing/dispatcher.py).

const CATEGORIES = [
  {
    id: "email",
    pattern: /\b(email|e-mail|gmail|inbox|surat masuk)\b/i,
    formal: [
      "Baik, saya cek email Anda dulu.",
      "Siap, saya periksa inbox Gmail sebentar.",
      "Baik, saya buka email terkait dulu ya.",
    ],
    english: [
      "Got it, I am checking your email now.",
      "I will check your Gmail inbox first.",
    ],
    santai: [
      "Oke, aku cek email dulu ya.",
      "Siap! Aku intip inbox dulu sebentar.",
    ],
  },
  {
    id: "whatsapp",
    pattern: /\b(whatsapp|wa)\b/i,
    formal: ["Baik, saya periksa WhatsApp dulu."],
    english: ["Got it, I am checking WhatsApp first."],
    santai: ["Oke, aku cek WA dulu ya."],
  },
  {
    id: "calendar",
    pattern: /\b(jadwalkan|reminder|agenda|kalender|calendar)\b/i,
    formal: [
      "Baik, saya periksa kalender dulu.",
      "Siap, saya proses jadwalnya sebentar.",
    ],
    english: [
      "Got it, I am checking your calendar.",
      "I will look at the schedule now.",
    ],
    santai: ["Oke, aku cek kalender dulu ya."],
  },
  {
    id: "media",
    pattern: /\b(putar(?:kan)?|mainkan|musik|lagu|video|youtube|spotify)\b/i,
    formal: [
      "Baik, saya siapkan medianya sebentar.",
      "Siap, saya carikan lagu/videonya dulu.",
    ],
    english: [
      "Got it, I am preparing the media.",
      "I will look for that now.",
    ],
    santai: ["Oke, aku putarkan sebentar ya."],
  },
  {
    id: "creation",
    pattern: /\b(buat(?:kan)?|bikin(?:kan)?)\b.*\b(html|website|dashboard|aplikasi|presentasi|ppt|slide)\b/i,
    formal: [
      "Baik, saya mulai buatkan sekarang.",
      "Siap, saya kerjakan pembuatannya dulu.",
    ],
    english: [
      "Got it, I will start creating it now.",
      "I am working on the creation now.",
    ],
    santai: ["Oke, aku bikinin dulu ya, bentar."],
  },
  {
    id: "file",
    pattern: /\b(file|folder|dokumen|laporan|xlsx|docx|pdf)\b/i,
    formal: [
      "Baik, saya buka dan periksa filenya dulu.",
      "Siap, saya baca dokumennya sebentar.",
    ],
    english: [
      "Got it, I am checking the file now.",
      "I will read the document first.",
    ],
    santai: ["Oke, aku buka filenya dulu ya."],
  },
  {
    id: "search",
    pattern: /\b(cari(?:kan)?|temukan|informasi|cek harga|kurs|cuaca|berita|jadwal)\b/i,
    formal: [
      "Baik, saya carikan informasinya dulu.",
      "Siap, saya cari datanya sebentar ya.",
      "Baik, saya telusuri informasi tersebut dulu.",
    ],
    english: [
      "Got it, I am looking that up.",
      "I will check the information now.",
    ],
    santai: ["Oke, aku carikan dulu ya.", "Siap! Bentar aku cari infonya."],
  },
];

const GENERAL = {
  formal: [
    "Baik, saya proses sebentar.",
    "Siap, saya kerjakan sekarang.",
    "Baik, mohon tunggu sebentar ya.",
  ],
  english: [
    "Got it, I am working on it.",
    "I will handle that now.",
    "One moment, I am checking.",
  ],
  santai: [
    "Oke, bentar aku cek ya.",
    "Siap! Proses dulu sebentar.",
    "Baik, aku kerjain dulu ya.",
  ],
};

function pickRandom(list) {
  return list[Math.floor(Math.random() * list.length)];
}

function isEnglishMessage(message) {
  const text = String(message || "").toLowerCase();
  const englishHits = text.match(/\b(what|who|where|when|why|how|is|are|am|can|could|would|should|do|does|did|your|you|my|me|name|schedule|email|message|please|thanks|thank|hello|hi)\b/g) || [];
  const indonesianHits = text.match(/\b(apa|siapa|dimana|di mana|kapan|kenapa|bagaimana|bisa|kamu|anda|saya|aku|nama|jadwal|pesan|tolong|terima|kasih|halo)\b/g) || [];
  return englishHits.length >= Math.max(1, indonesianHits.length + 1);
}

export function pickQuickAck(message, tone = "formal") {
  const text = message || "";
  const toneKey = isEnglishMessage(text) ? "english" : tone === "santai" ? "santai" : "formal";
  const category = CATEGORIES.find((entry) => entry.pattern.test(text));
  const pool = (category ? category[toneKey] : null) || GENERAL[toneKey];
  return pickRandom(pool);
}
