import React, { useEffect, useRef, useState } from "react";
import AICore from "./AICore.jsx";
import MessageRow from "./chat/MessageRow.jsx";
import ProcessPanel from "./chat/ProcessPanel.jsx";
import { MicIcon, SpeakerIcon } from "./chat/icons.jsx";
import { useVoiceCapture } from "../hooks/useVoiceCapture.js";

export default function ChatPanel({
  messages,
  onSend,
  onAttachFile,
  onSaveMemory,
  busy,
  processState,
  onStopProcess,
  onContinueProcess,
  voiceReading,
  aiSource,
  agentStatus,
  voiceOutputEnabled,
  onToggleVoiceOutput,
  onStopVoiceReading,
  onVoiceStopCommand,
  voiceCaptureStopSignal = 0,
  ttsSupported,
  tone = "formal",
}) {
  const [input, setInput] = useState("");
  const endRef = useRef(null);
  const fileInputRef = useRef(null);
  const textareaRef = useRef(null);

  function submit(text, options = {}) {
    const { amend = false } = options;
    const value = (text ?? input).trim();
    if (!value) return;
    onSend(value, options);
    setInput("");
  }

  const { recording, micStatus, micLevel, startVoiceCapture, stopVoiceCapture } = useVoiceCapture({
    busy,
    voiceReading,
    onStopVoiceReading,
    onVoiceStopCommand,
    setInputValue: setInput,
    submit,
    stopSignal: voiceCaptureStopSignal,
  });

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 120)}px`;
  }, [input]);

  function handleComposerKeyDown(event) {
    if (event.key !== "Enter") return;
    if (!event.shiftKey) {
      event.preventDefault();
      submit();
    }
  }

  function handleFileChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file && onAttachFile) onAttachFile(file);
  }

  return (
    <div className="chat-panel">
      <AICore status={agentStatus} aiSource={aiSource} tone={tone} />
      {voiceReading && ttsSupported && (
        <div className="voice-reading-panel">
          <span>ManOs is reading the response</span>
          <button type="button" onClick={onStopVoiceReading}>
            Stop voice
          </button>
        </div>
      )}
      <ProcessPanel
        state={processState}
        onStop={onStopProcess}
        onContinue={onContinueProcess}
      />
      {micStatus && (
        <div className={"mic-status" + (recording ? " active" : "") }>
          <span>{micStatus}</span>
          <b style={{ transform: `scaleX(${Math.max(0.08, micLevel)})` }} />
        </div>
      )}

      <div className="messages">
        {messages.map((m) => (
          <MessageRow msg={m} key={m.id} onSaveMemory={onSaveMemory} />
        ))}
        <div ref={endRef} />
      </div>

      <div className="composer">
        <input
          ref={fileInputRef}
          type="file"
          className="file-input"
          onChange={handleFileChange}
          disabled={busy}
        />
        <button
          type="button"
          className="attach-btn"
          onClick={() => fileInputRef.current?.click()}
          disabled={busy}
          title="Attach a file as conversation context"
        >
          +
        </button>
        <button
          type="button"
          className={"speaker-btn" + (!voiceOutputEnabled ? " muted" : "")}
          onClick={onToggleVoiceOutput}
          disabled={!ttsSupported}
          title={
            ttsSupported
              ? voiceOutputEnabled
                ? "Turn off ManOs voice"
                : "Turn on ManOs voice"
              : "This browser does not support text-to-speech"
          }
        >
          <SpeakerIcon muted={!voiceOutputEnabled} />
        </button>
        <button
          type="button"
          className={"mic-btn" + (recording ? " active" : "")}
          onClick={recording ? stopVoiceCapture : startVoiceCapture}
          disabled={busy && !recording}
          title={recording ? "Stop voice input" : "Talk to ManOs"}
        >
          <MicIcon active={recording} />
        </button>
        {voiceReading && ttsSupported && (
          <button
            type="button"
            className="stop-voice-btn"
            onClick={onStopVoiceReading}
            title="Stop reading response"
          >
            Stop
          </button>
        )}
        <textarea
          ref={textareaRef}
          value={input}
          placeholder="Tell ManOs what you want to do..."
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleComposerKeyDown}
          disabled={busy}
          rows={1}
        />
        <button className="send-btn" onClick={() => submit()} disabled={busy || !input.trim()}>
          Send
        </button>
      </div>
    </div>
  );
}
