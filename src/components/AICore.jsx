import React from "react";

// Visual "reactor" ManOs — pengganti header chat standar dengan sesuatu yang
// terasa hidup, sesuai permintaan: animasi visual AI, bukan tampilan chat
// generik. Status yang didukung: idle, thinking (menunggu AI), speaking
// (assistant sedang "berbicara").
//
// Murni CSS/SVG, tanpa library animasi tambahan, supaya tetap ringan.

// Copy disesuaikan tone (formal/santai) supaya suara ManOs konsisten dengan
// system prompt backend -- personal, ringkas, tidak berjarak seperti robot
// customer service.
const STATUS_COPY = {
  formal: {
    idle: "Ready when you are",
    thinking: "One moment, thinking...",
    speaking: "Delivering response...",
  },
  santai: {
    idle: "Ready, go ahead",
    thinking: "Hold on, thinking...",
    speaking: "Responding...",
  },
};

const BAR_COUNT = 9;

export default function AICore({ status = "idle", aiSource = "unknown", tone = "formal" }) {
  const bars = Array.from({ length: BAR_COUNT });
  const copy = STATUS_COPY[tone] || STATUS_COPY.formal;

  return (
    <div className={`ai-core-stage state-${status}`}>
      <div className="ai-core-glow" />

      <div className="ai-core-rings">
        <svg viewBox="0 0 200 200" className="ai-core-svg">
          <circle className="ring ring-outer" cx="100" cy="100" r="88" />
          <circle className="ring ring-mid" cx="100" cy="100" r="70" />
          <circle className="ring ring-inner" cx="100" cy="100" r="52" />
          <circle className="core-dot" cx="100" cy="100" r="30" />
        </svg>

        <div className="ai-core-bars">
          {bars.map((_, i) => (
            <span key={i} className="bar" style={{ animationDelay: `${i * 70}ms` }} />
          ))}
        </div>
      </div>

      <div className="ai-core-label">
        <div className="ai-core-status">{copy[status] || copy.idle}</div>
        <div className="ai-core-sub">
          {aiSource === "openai-gpt5.6"
            ? "GPT-5.6 · OpenAI"
            : aiSource === "gemini-vertex"
            ? "Gemini · Vertex AI"
            : aiSource === "gmail"
            ? "Gmail live"
            : aiSource === "whatsapp"
            ? "WhatsApp live"
            : aiSource === "vscode"
            ? "VS Code live"
            : aiSource === "backend-error"
            ? "Backend offline"
            : "ManOs"}
        </div>
      </div>
    </div>
  );
}
