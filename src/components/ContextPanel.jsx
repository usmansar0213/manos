import React from "react";
import MemoryPanel from "./MemoryPanel.jsx";
import AuditLogPanel from "./AuditLogPanel.jsx";

export default function ContextPanel({ turn, memory, onConfirmMemory, auditLog, activeTab, onTabChange }) {
  return (
    <div className="panel">
      <div className="tabs">
        <button
          className={"tab-btn" + (activeTab === "context" ? " active" : "")}
          onClick={() => onTabChange("context")}
        >
          Context
        </button>
        <button
          className={"tab-btn" + (activeTab === "memory" ? " active" : "")}
          onClick={() => onTabChange("memory")}
        >
          Memory
        </button>
        <button
          className={"tab-btn" + (activeTab === "audit" ? " active" : "")}
          onClick={() => onTabChange("audit")}
        >
          Audit Log
        </button>
      </div>

      {activeTab === "context" && (
        <>
          <div className="context-block">
            <h3>Goal</h3>
            {turn ? (
              <div className="chain-step">
                <b>{turn.goal.id}</b> — {turn.goal.title}
              </div>
            ) : (
              <div className="empty-hint">No active goal yet. Send a message to begin.</div>
            )}
          </div>

          <div className="context-block">
            <h3>Decomposition (Section 14.3)</h3>
            {turn ? (
              <div className="chain">
                <div className="chain-step">
                  <b>Capability:</b> {turn.goal.capability}
                </div>
                <div className="chain-step">
                  <b>Department:</b> {turn.department || "—"}
                </div>
                <div className="chain-step">
                  <b>Agent:</b> {turn.goal.agent}
                </div>
              </div>
            ) : (
              <div className="empty-hint">—</div>
            )}
          </div>

          <div className="context-block">
            <h3>Objectives</h3>
            {turn && turn.objectives.length ? (
              <div className="chain">
                {turn.objectives.map((o, i) => (
                  <div className="chain-step" key={i}>
                    {o}
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-hint">—</div>
            )}
          </div>

          <div className="context-block">
            <h3>Tasks</h3>
            {turn && turn.tasks.length ? (
              <div className="chain">
                {turn.tasks.map((t, i) => (
                  <div className="chain-step" key={i}>
                    {t}
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-hint">—</div>
            )}
          </div>
        </>
      )}

      {activeTab === "memory" && (
        <MemoryPanel memory={memory} onConfirmMemory={onConfirmMemory} />
      )}

      {activeTab === "audit" && <AuditLogPanel auditLog={auditLog} />}
    </div>
  );
}
