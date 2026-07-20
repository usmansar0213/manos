import React from "react";

const departments = [
  { id: "communication", label: "Communication" },
  { id: "knowledge", label: "Knowledge" },
  { id: "research", label: "Research" },
  { id: "strategy", label: "Strategy" },
  { id: "operations", label: "Operations" },
  { id: "automation", label: "Automation" },
  { id: "memory", label: "Memory" },
  { id: "security", label: "Security & Governance" },
  { id: "platform", label: "Platform" },
];

function skillConnected(skills, id) {
  return Boolean(skills.find((skill) => skill.id === id)?.connected);
}

function StatusItem({ label, state, detail }) {
  const stateClass = state === true ? "ok" : state === false ? "down" : "checking";
  const text = state === true ? "Online" : state === false ? "Not Connected" : "Checking";
  return (
    <div className={`system-status-item ${stateClass}`} title={detail || label}>
      <span className="system-status-dot" />
      <span className="system-status-label">{label}</span>
      <span className="system-status-text">{text}</span>
    </div>
  );
}

export default function Sidebar({
  activeDepartment,
  skills = [],
  systemStatus = { reachable: null },
  tone,
  onToneChange,
  voiceOutputEnabled,
  onVoiceOutputChange,
  ttsSupported,
}) {
  const backendReachable = systemStatus.reachable === true || skills.length > 0;
  const aiConnected = systemStatus.ai_configured ?? false;
  const voiceApiConnected = systemStatus.voice_api_configured ?? false;
  const aiProviderLabel =
    systemStatus.ai_provider === "gpt"
      ? "GPT"
      : systemStatus.ai_provider === "gemini"
      ? "Gemini"
      : "AI backend";

  return (
    <div className="panel">
      <div className="brand">
        <div className="brand-ring">M</div>
        <div>
          <div className="brand-name">ManOs</div>
          <div className="brand-sub">Personal AI Operating System</div>
        </div>
      </div>

      <div className="section-title">Connection Status</div>
      <div className="system-status-grid">
        <StatusItem label="Backend" state={backendReachable} />
        <StatusItem
          label="AI"
          state={backendReachable ? aiConnected : false}
          detail={systemStatus.ai_model ? `${aiProviderLabel}: ${systemStatus.ai_model}` : aiProviderLabel}
        />
        <StatusItem
          label="API Voice"
          state={backendReachable ? voiceApiConnected : false}
          detail={
            systemStatus.voice_stt_model && systemStatus.voice_tts_model
              ? `STT: ${systemStatus.voice_stt_model} / TTS: ${systemStatus.voice_tts_model}`
              : "OpenAI voice API"
          }
        />
        <StatusItem label="Gmail" state={backendReachable ? skillConnected(skills, "email") : false} />
        <StatusItem label="Calendar" state={backendReachable ? skillConnected(skills, "calendar") : false} />
        <StatusItem label="Marketplace" state={backendReachable ? skillConnected(skills, "marketplace") : false} />
        <StatusItem label="WhatsApp" state={backendReachable ? skillConnected(skills, "whatsapp") : false} />
        <StatusItem label="VS Code" state={backendReachable ? skillConnected(skills, "vscode") : false} />
      </div>

      <div className="section-title">Tone</div>
      <div className="tone-toggle">
        <button
          className={"tone-btn" + (tone === "formal" ? " active" : "")}
          onClick={() => onToneChange("formal")}
        >
          Formal
        </button>
        <button
          className={"tone-btn" + (tone === "santai" ? " active" : "")}
          onClick={() => onToneChange("santai")}
        >
          Casual
        </button>
      </div>

      <div className="section-title">AI Voice (Text-to-Speech)</div>
      <div className="tone-toggle">
        <button
          className={"tone-btn" + (voiceOutputEnabled ? " active" : "")}
          onClick={() => onVoiceOutputChange(true)}
          disabled={!ttsSupported}
        >
          On
        </button>
        <button
          className={"tone-btn" + (!voiceOutputEnabled ? " active" : "")}
          onClick={() => onVoiceOutputChange(false)}
        >
          Off
        </button>
      </div>
      {!ttsSupported && (
        <p style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4 }}>
          This browser does not support text-to-speech.
        </p>
      )}

      <div className="section-title">AI Departments</div>
      <div className="dept-list">
        {departments.map((d) => (
          <div
            key={d.id}
            className={"dept-badge" + (activeDepartment === d.id ? " active" : "")}
          >
            <span className="dept-dot" />
            {d.label}
          </div>
        ))}
      </div>

      <div className="section-title">Skill Registry</div>
      <div className="dept-list">
        {skills.length === 0 && <div className="empty-hint">No backend skills detected yet.</div>}
        {skills.map((skill) => (
          <div key={skill.id} className={"dept-badge" + (skill.connected ? " active" : "") }>
            <span className="dept-dot" />
            {skill.name}
          </div>
        ))}
      </div>

      <div className="section-title">About ManOs</div>
      <p style={{ fontSize: 11.5, color: "var(--text-dim)", lineHeight: 1.5 }}>
        ManOs uses a backend service for AI, Voice API, Gmail, WhatsApp, and VS Code Bridge.
        If the backend is unavailable, the app will show a connection warning.
      </p>
    </div>
  );
}
