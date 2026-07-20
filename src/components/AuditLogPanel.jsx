import React from "react";

function tagClass(status) {
  if (status === "approved") return "tag approved";
  if (status === "rejected") return "tag rejected";
  return "tag info";
}

function tagLabel(status) {
  if (status === "approved") return "Approved";
  if (status === "rejected") return "Rejected";
  return "Info";
}

export default function AuditLogPanel({ auditLog }) {
  return (
    <div>
      <div className="context-block">
        <h3>Audit Trail (Section 11.13 / 14.4)</h3>
        {auditLog.length === 0 && (
          <div className="empty-hint">No activity recorded yet.</div>
        )}
        {auditLog
          .slice()
          .reverse()
          .map((a) => (
            <div className="audit-item" key={a.id}>
              <div className="label">
                {new Date(a.timestamp).toLocaleTimeString("en-US")}
                <span className={tagClass(a.status)}>{tagLabel(a.status)}</span>
              </div>
              <div>{a.detail}</div>
            </div>
          ))}
      </div>
    </div>
  );
}
