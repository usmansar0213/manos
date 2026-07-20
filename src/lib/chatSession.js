// Pure, framework-free helpers shared by the chat hooks: id generators,
// session-id persistence, the initial welcome message, and small timing
// helpers. Kept dependency-free so they're trivial to reuse/test.

let msgCounter = 1;
export function nextMsgId() {
  return `msg-${msgCounter++}`;
}

let auditCounter = 1;
export function nextAuditId() {
  return `audit-${auditCounter++}`;
}

export function getSessionId() {
  const existing = window.localStorage.getItem("manos.sessionId");
  if (existing) return existing;
  const sessionId = `session-${crypto.randomUUID()}`;
  window.localStorage.setItem("manos.sessionId", sessionId);
  return sessionId;
}

export function getInitialVoiceOutputEnabled() {
  return window.localStorage.getItem("manos.voiceOutputEnabled") !== "false";
}

export function createWelcomeMessage() {
  return {
    id: nextMsgId(),
    role: "assistant",
    text:
      "Hi, I am ManOs. I am checking required connections before we start.",
    refs: [],
    startup: true,
    timestamp: new Date().toISOString(),
  };
}

function skillConnected(skills, id) {
  return Boolean((skills || []).find((skill) => skill.id === id)?.connected);
}

export function createStartupReadyMessage(systemStatus = {}) {
  const skills = systemStatus.skills || [];
  const backendReady = systemStatus.reachable === true;
  const aiReady = backendReady && systemStatus.ai_configured === true;
  const voiceApiReady = backendReady && systemStatus.voice_api_configured === true;
  const required = [
    ["Backend", backendReady],
    ["AI", aiReady],
    ["API Voice", voiceApiReady],
  ];
  const missingRequired = required.filter(([, ready]) => !ready).map(([label]) => label);
  const requiredText = missingRequired.length
    ? `Required connections are incomplete: ${missingRequired.join(", ")} are not ready yet.`
    : "All required connections are online and ready to use.";

  const optional = [
    ["Gmail", skillConnected(skills, "email")],
    ["Calendar", skillConnected(skills, "calendar")],
    ["Marketplace", skillConnected(skills, "marketplace")],
    ["WhatsApp", skillConnected(skills, "whatsapp")],
    ["VS Code", skillConnected(skills, "vscode")],
  ];
  const readyOptional = optional.filter(([, ready]) => ready).map(([label]) => label);
  const optionalText = readyOptional.length
    ? `Optional connections online: ${readyOptional.join(", ")}.`
    : "Optional connections are not enabled yet.";

  return {
    id: nextMsgId(),
    role: "assistant",
    text: `Hi, I am ManOs. ${requiredText} ${optionalText}`,
    refs: [],
    startup: true,
    timestamp: new Date().toISOString(),
  };
}

// Berapa lama status "speaking" ditampilkan, kira-kira mengikuti panjang teks
// respons supaya terasa seperti sedang "berbicara", bukan sekadar berkedip.
export function speakingDurationFor(text) {
  const ms = (text || "").length * 35;
  return Math.min(4200, Math.max(1100, ms));
}

// Berapa lama menunggu jawaban asli sebelum menampilkan quick-ack lokal
// ("Baik, saya cek dulu..."). Cukup singkat supaya terasa responsif, tapi
// cukup panjang supaya jawaban fastpath/deterministik (yang memang instan)
// tidak sempat diselingi ack yang tidak perlu.
export const QUICK_ACK_DELAY_MS = 500;

export function quietForExternalMedia(actionType) {
  return actionType === "open_media" || actionType === "open_marketplace";
}
