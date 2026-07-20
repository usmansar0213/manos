import React from "react";

export default function MemoryPanel({ memory }) {
  return (
    <div>
      <div className="context-block">
        <h3>Long-Term Memory (Section 6.12)</h3>
        {memory.length === 0 && <div className="empty-hint">No saved memories yet.</div>}
        {memory.map((m) => (
          <div className="mem-item" key={m.id}>
            <div className="label">{m.label}</div>
            <div>{m.value}</div>
          </div>
        ))}
      </div>
      <p style={{ fontSize: 11.5, color: "var(--text-dim)", lineHeight: 1.5 }}>
        Per BRD FR-07: new entries are saved only after your explicit
        confirmation in chat, never automatically.
      </p>
    </div>
  );
}
