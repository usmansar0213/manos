import React from "react";
import { describeAction } from "../lib/approvalPolicy";

export default function ApprovalModal({ pending, approving = false, onApprove, onReject }) {
  if (!pending) return null;

  return (
    <div className="modal-overlay">
      <div className="modal-card">
        <h2>Approval Required</h2>
        <p>
          ManOs wants to perform the following external-impact action
          (Section 14.4 — Consolidated Approval Policy). This action will not
          run without your approval.
        </p>
        <div
          style={{
            fontSize: 13,
            marginBottom: 16,
            padding: "10px 12px",
            border: "1px solid var(--border)",
            borderRadius: 7,
            background: "var(--panel-alt)",
          }}
        >
          <b>{describeAction(pending.actionType)}</b>
          <div style={{ color: "var(--text-dim)", marginTop: 4, fontSize: 12 }}>
            Related goal: "{pending.goalTitle}"
          </div>
        </div>
        <div className="modal-actions">
          <button type="button" className="btn-reject" onClick={onReject} disabled={approving}>
            Reject
          </button>
          <button type="button" className="btn-approve" onClick={onApprove} disabled={approving}>
            {approving ? "Saving..." : "Approve"}
          </button>
        </div>
      </div>
    </div>
  );
}
