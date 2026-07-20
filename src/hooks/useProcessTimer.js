import { useRef, useState } from "react";

const LONG_PROCESS_MS = 15000;
const MIN_VISIBLE_MS = 700;

// Tracks the "ManOs sedang menyiapkan respons..." progress panel: elapsed
// time since a request started, and whether the "this is taking a while"
// decision prompt (Stop/Lanjut) should show. Also owns the AbortController
// ref used to cancel the in-flight backend request.
export function useProcessTimer() {
  const [processState, setProcessState] = useState({
    active: false,
    elapsedMs: 0,
    showDecision: false,
    nextPromptMs: LONG_PROCESS_MS,
  });
  const processInterval = useRef(null);
  const finishTimer = useRef(null);
  const startedAtRef = useRef(0);
  const requestController = useRef(null);

  function start() {
    if (processInterval.current) clearInterval(processInterval.current);
    if (finishTimer.current) clearTimeout(finishTimer.current);
    const startedAt = Date.now();
    startedAtRef.current = startedAt;
    setProcessState({
      active: true,
      elapsedMs: 0,
      showDecision: false,
      nextPromptMs: LONG_PROCESS_MS,
    });
    processInterval.current = setInterval(() => {
      const elapsedMs = Date.now() - startedAt;
      setProcessState((prev) => ({
        ...prev,
        active: true,
        elapsedMs,
        showDecision: prev.showDecision || elapsedMs >= prev.nextPromptMs,
      }));
    }, 250);
  }

  function finish() {
    requestController.current = null;
    const elapsedVisibleMs = Date.now() - startedAtRef.current;
    if (startedAtRef.current && elapsedVisibleMs < MIN_VISIBLE_MS) {
      if (finishTimer.current) clearTimeout(finishTimer.current);
      finishTimer.current = setTimeout(() => finish(), MIN_VISIBLE_MS - elapsedVisibleMs);
      return;
    }
    if (processInterval.current) clearInterval(processInterval.current);
    if (finishTimer.current) clearTimeout(finishTimer.current);
    processInterval.current = null;
    finishTimer.current = null;
    startedAtRef.current = 0;
    setProcessState((prev) => ({
      ...prev,
      active: false,
      elapsedMs: 0,
      showDecision: false,
      nextPromptMs: LONG_PROCESS_MS,
    }));
  }

  function continueLonger() {
    setProcessState((prev) => ({
      ...prev,
      showDecision: false,
      nextPromptMs: prev.elapsedMs + LONG_PROCESS_MS,
    }));
  }

  function abortActive() {
    requestController.current?.abort();
  }

  function cleanup() {
    if (processInterval.current) clearInterval(processInterval.current);
    if (finishTimer.current) clearTimeout(finishTimer.current);
    requestController.current?.abort();
  }

  return { processState, requestController, start, finish, continueLonger, abortActive, cleanup };
}
