import React from "react";
import { FILE_PATH_RE, formatMessageTime, isImagePath, publicPathHref } from "./messageFormatting.js";

function renderMessageText(text) {
  const value = String(text || "");
  const nodes = [];
  let lastIndex = 0;

  for (const match of value.matchAll(FILE_PATH_RE)) {
    const raw = match[0];
    const filePath = match[1];
    const index = match.index ?? 0;
    if (index > lastIndex) nodes.push(value.slice(lastIndex, index));
    const href = publicPathHref(filePath);
    if (isImagePath(filePath)) {
      nodes.push(
        <span className="image-result" key={`${filePath}-${index}`}>
          <a className="file-link" href={href} target="_blank" rel="noreferrer">
            {filePath}
          </a>
          <a className="image-preview-link" href={href} target="_blank" rel="noreferrer" title="Buka gambar">
            <img src={href} alt={filePath} loading="lazy" />
          </a>
        </span>
      );
    } else {
      nodes.push(
        <a
          className="file-link"
          href={href}
          target="_blank"
          rel="noreferrer"
          key={`${filePath}-${index}`}
        >
          {filePath}
        </a>
      );
    }
    lastIndex = index + raw.length;
  }

  if (lastIndex < value.length) nodes.push(value.slice(lastIndex));
  return nodes.length ? nodes : value;
}

export default function MessageRow({ msg, onSaveMemory }) {
  const isUser = msg.role === "user";
  return (
    <div className={"msg-row " + (isUser ? "user" : "assistant") + (msg.quickAck ? " quick-ack" : "")}>
      <div className="msg-avatar">{isUser ? "U" : "M"}</div>
      <div>
        <div className="bubble">
          {renderMessageText(msg.text)}
          {msg.refs && msg.refs.length > 0 && (
            <div className="refs">
              {msg.refs.map((r, i) => (
                <span className="ref-chip" key={i}>
                  {r.type}: {r.label}
                </span>
              ))}
            </div>
          )}
          {msg.memoryProposal && !msg.memoryProposal.resolved && (
            <div style={{ marginTop: 10, display: "flex", gap: 8 }}>
              <button
                className="btn-approve"
                onClick={() => onSaveMemory(msg.id, true)}
              >
                Save to Memory
              </button>
              <button
                className="btn-reject"
                onClick={() => onSaveMemory(msg.id, false)}
              >
                Do not save
              </button>
            </div>
          )}
          {msg.memoryProposal && msg.memoryProposal.resolved && (
            <div className="msg-meta">
              {msg.memoryProposal.saved ? "✔ Saved to Memory" : "Not saved"}
            </div>
          )}
        </div>
        <div className="msg-meta">
          {formatMessageTime(msg.timestamp)}
        </div>
      </div>
    </div>
  );
}
