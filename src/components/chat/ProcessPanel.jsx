import React from "react";

export default function ProcessPanel({ state, onStop, onContinue }) {
  if (!state?.active) return null;
  const seconds = Math.max(1, Math.round((state.elapsedMs || 0) / 1000));
  const progress = Math.min(96, 12 + ((state.elapsedMs || 0) / 30000) * 84);

  return (
    <div className={"process-panel" + (state.showDecision ? " needs-decision" : "") }>
      <div className="process-copy">
        <span>ManOs is preparing a response</span>
        <b>{seconds}s</b>
      </div>
      <div className="process-track" aria-label="ManOs process progress">
        <span style={{ width: `${progress}%` }} />
      </div>
      {state.showDecision && (
        <div className="process-actions">
          <span>This process is taking longer than usual.</span>
          <button type="button" className="process-stop" onClick={onStop}>Stop</button>
          <button type="button" className="process-continue" onClick={onContinue}>Continue</button>
        </div>
      )}
    </div>
  );
}
