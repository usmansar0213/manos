import { useEffect, useRef, useState } from "react";
import { buildTurnFromAIResponse } from "../lib/chiefAgent.js";
import {
  askChiefAgentAI,
  checkBackendHealth,
  executeApprovedAction,
  getAuditLog,
  getMemory,
  getSkillRegistry,
  saveAuditEntry,
  saveMemoryEntry,
  uploadAttachment,
} from "../lib/aiClient.js";
import { detectSpeechLang, isTTSSupported, primeSpeechOutput, speak, stopSpeaking } from "../lib/voice.js";
import {
  createStartupReadyMessage,
  createWelcomeMessage,
  getInitialVoiceOutputEnabled,
  getSessionId,
  nextAuditId,
  nextMsgId,
  quietForExternalMedia,
  speakingDurationFor,
} from "../lib/chatSession.js";
import { pickQuickAck } from "../lib/quickAck.js";
import { useProcessTimer } from "./useProcessTimer.js";

// Top-level orchestration hook for the whole ManOs chat experience: message
// history, memory/audit logs, voice input/output, the long-process timer,
// and approval flow. App.jsx just wires this hook's return value to the
// presentational components (Sidebar/ChatPanel/ContextPanel/ApprovalModal).
export function useManosChat() {
  const [messages, setMessages] = useState(() => [createWelcomeMessage()]);
  const [sessionId] = useState(getSessionId);
  const [memory, setMemory] = useState([]);
  const [auditLog, setAuditLog] = useState([]);
  const [activeDepartment, setActiveDepartment] = useState(null);
  const [currentTurn, setCurrentTurn] = useState(null);
  const [pendingApproval, setPendingApproval] = useState(null);
  const [approving, setApproving] = useState(false);
  const [tone, setTone] = useState("formal");
  const [rightTab, setRightTab] = useState("context");
  const [busy, setBusy] = useState(false);
  const [aiSource, setAiSource] = useState("unknown");
  const [skills, setSkills] = useState([]);
  const [systemStatus, setSystemStatus] = useState({ reachable: null });
  const [agentStatus, setAgentStatus] = useState("idle"); // "idle" | "thinking" | "speaking"
  const [voiceReading, setVoiceReading] = useState(false);
  const [voiceOutputEnabled, setVoiceOutputEnabled] = useState(getInitialVoiceOutputEnabled);
  const [voiceCaptureStopSignal, setVoiceCaptureStopSignal] = useState(0);
  const ttsSupported = isTTSSupported();
  const busyRef = useRef(false);
  const speakingTimer = useRef(null);
  const speechTurnRef = useRef(0);
  const startupGreetingSentRef = useRef(false);
  const pendingStartupSpeechRef = useRef("");
  // Saat handleSend perlu mengganti request berjalan secara internal, abort
  // itu tidak boleh memunculkan pesan "proses dihentikan" -- beda dengan klik
  // tombol Stop manual di ProcessPanel.
  const suppressAbortMessageRef = useRef(false);
  // Counter untuk menandai request terbaru. Tetap dipakai saat request lama
  // dibatalkan internal agar state tidak tertimpa respons basi.
  const quickAckGenerationRef = useRef(0);

  const processTimer = useProcessTimer();

  useEffect(() => {
    busyRef.current = busy;
  }, [busy]);

  useEffect(() => {
    let cancelled = false;
    getSkillRegistry()
      .then((data) => {
        if (!cancelled) setSkills(data.skills || []);
      })
      .catch((err) => {
        if (!cancelled) {
          setSkills([]);
          addAudit("warning", `Skill registry belum tersedia: ${err.message}`);
        }
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer;

    async function refreshStatus() {
      const status = await checkBackendHealth();
      if (cancelled) return;
      setSystemStatus(status);
      if (Array.isArray(status.skills)) {
        setSkills(status.skills);
      }
      if (!startupGreetingSentRef.current) {
        startupGreetingSentRef.current = true;
        const startupMessage = createStartupReadyMessage(status);
        setMessages((prev) => {
          if (prev.length === 1 && prev[0].startup) return [startupMessage];
          return [...prev, startupMessage];
        });
        if (status.reachable === true && voiceOutputEnabled && ttsSupported) {
          pendingStartupSpeechRef.current = startupMessage.text;
          flashSpeaking(startupMessage.text, {
            onStart: () => {
              pendingStartupSpeechRef.current = "";
            },
          });
        }
      }
      timer = window.setTimeout(refreshStatus, 10000);
    }

    refreshStatus();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    return () => {
      processTimer.cleanup();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    function unlockStartupSpeech(event) {
      if (!pendingStartupSpeechRef.current || !voiceOutputEnabled || !ttsSupported) return;
      if (event.target?.closest?.(".mic-btn")) return;
      const text = pendingStartupSpeechRef.current;
      pendingStartupSpeechRef.current = "";
      primeSpeechOutput("id-ID");
      flashSpeaking(text, {
        onStart: () => {
          pendingStartupSpeechRef.current = "";
        },
      });
    }

    window.addEventListener("pointerdown", unlockStartupSpeech, { capture: true });
    window.addEventListener("keydown", unlockStartupSpeech, { capture: true });
    return () => {
      window.removeEventListener("pointerdown", unlockStartupSpeech, { capture: true });
      window.removeEventListener("keydown", unlockStartupSpeech, { capture: true });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voiceOutputEnabled, ttsSupported]);

  // Muat Long-Term Memory & Audit Log yang tersimpan di backend untuk
  // sessionId ini -- supaya keduanya tetap ada setelah refresh browser,
  // bukan mulai kosong lagi setiap kali (lihat routers/memory.py).
  useEffect(() => {
    let cancelled = false;
    getMemory(sessionId)
      .then((entries) => {
        if (!cancelled) setMemory(entries);
      })
      .catch((err) => console.warn("Failed to load saved memory:", err.message));
    getAuditLog(sessionId)
      .then((entries) => {
        if (!cancelled) setAuditLog(entries);
      })
      .catch((err) => console.warn("Failed to load saved audit log:", err.message));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Optimistic-local-lalu-sinkron-backend: entri langsung tampil di UI
  // dengan id sementara ("pending-..."), lalu ditukar dengan entri hasil
  // simpan backend begitu selesai supaya persisten lintas refresh/channel.
  // Kalau backend gagal/tidak tersedia, entri lokal tetap tampil (tidak
  // memutus alur chat), hanya tidak persisten.
  function addAudit(status, detail) {
    const pendingId = `pending-${nextAuditId()}`;
    setAuditLog((prev) => [...prev, { id: pendingId, timestamp: new Date().toISOString(), status, detail }]);
    saveAuditEntry(sessionId, status, detail)
      .then((saved) => {
        setAuditLog((prev) => prev.map((entry) => (entry.id === pendingId ? saved : entry)));
      })
      .catch((err) => console.warn("Failed to save audit log to backend:", err.message));
  }

  function handleContinueProcess() {
    processTimer.continueLonger();
    addAudit("info", "Long-running process continued by user.");
  }

  function handleStopProcess() {
    processTimer.abortActive();
    addAudit("rejected", "Long-running process stopped by user.");
  }

  function handleVoiceStopCommand() {
    speechTurnRef.current += 1;
    stopSpeaking();
    setVoiceReading(false);
    processTimer.abortActive();
    setVoiceCaptureStopSignal((value) => value + 1);
    if (!busyRef.current) {
      processTimer.finish();
      setBusy(false);
      setAgentStatus("idle");
    }
    addAudit("rejected", 'All processes stopped via voice command "stop".');
  }

  // Menyuarakan jawaban ManOs. Jika text-to-speech tersedia dan diaktifkan,
  // status "speaking" mengikuti durasi ucapan yang sesungguhnya (onstart/onend
  // dari speechSynthesis). Kalau tidak, jatuh ke perkiraan berbasis panjang
  // teks supaya animasi reaktor tetap terasa hidup walau tanpa suara.
  function flashSpeaking(text, { lang, onStart, onEnd } = {}) {
    const speechTurn = ++speechTurnRef.current;
    if (speakingTimer.current) clearTimeout(speakingTimer.current);

    if (voiceOutputEnabled && ttsSupported) {
      setVoiceReading(true);
      const speechLang = lang || detectSpeechLang(text);
      const started = speak(text, {
        lang: speechLang,
        onStart: () => {
          if (speechTurn !== speechTurnRef.current) return;
          if (onStart) onStart();
          setAgentStatus("speaking");
        },
        onEnd: () => {
          if (speechTurn !== speechTurnRef.current) return;
          setVoiceReading(false);
          if (onEnd) onEnd();
          setAgentStatus(busyRef.current ? "thinking" : "idle");
        },
      });
      if (started) return;
      setVoiceReading(false);
    }

    setVoiceReading(true);
    setAgentStatus("speaking");
    speakingTimer.current = setTimeout(() => {
      if (speechTurn !== speechTurnRef.current) return;
      setVoiceReading(false);
      if (onEnd) onEnd();
      setAgentStatus(busyRef.current ? "thinking" : "idle");
    }, speakingDurationFor(text));
  }

  function setVoiceOutput(next, playConfirmation = false) {
    setVoiceOutputEnabled(next);
    window.localStorage.setItem("manos.voiceOutputEnabled", String(next));

    if (!next) {
      speechTurnRef.current += 1;
      stopSpeaking();
      setVoiceReading(false);
      if (!busy) setAgentStatus("idle");
      return;
    }

    if (playConfirmation && ttsSupported) {
      primeSpeechOutput("id-ID");
      setVoiceReading(true);
      const started = speak("ManOs voice is on.", {
        lang: "id-ID",
        onStart: () => setAgentStatus("speaking"),
        onEnd: () => {
          setVoiceReading(false);
          if (!busy) setAgentStatus("idle");
        },
      });
      if (!started) setVoiceReading(false);
    }
  }

  function toggleVoiceOutput() {
    setVoiceOutput(!voiceOutputEnabled, !voiceOutputEnabled);
  }

  function handleStopVoiceReading() {
    speechTurnRef.current += 1;
    stopSpeaking();
    setVoiceReading(false);
    if (!busy) setAgentStatus("idle");
    addAudit("info", "ManOs voice playback stopped by user.");
  }

  async function handleSend(text, { amend = false, suppressVoiceOutput = false } = {}) {
    const requestSpeechLang = detectSpeechLang(text);

    if (!suppressVoiceOutput && voiceOutputEnabled && ttsSupported) {
      primeSpeechOutput(requestSpeechLang);
    }

    if (pendingApproval && !approving && reApprovalAccept(text)) {
      stopSpeaking();
      setVoiceReading(false);
      setMessages((prev) => [...prev, { id: nextMsgId(), role: "user", text, timestamp: new Date().toISOString() }]);
      await handleApprove();
      return;
    }

    if (pendingApproval && !approving && reApprovalReject(text)) {
      stopSpeaking();
      setVoiceReading(false);
      setMessages((prev) => [...prev, { id: nextMsgId(), role: "user", text, timestamp: new Date().toISOString() }]);
      handleReject();
      return;
    }

    if (processTimer.requestController.current) {
      // Request sebelumnya masih berjalan. Batalkan secara senyap agar hanya
      // request terbaru yang memproses state percakapan.
      suppressAbortMessageRef.current = true;
      processTimer.requestController.current.abort();
    }
    const requestGeneration = ++quickAckGenerationRef.current;

    stopSpeaking();
    setVoiceReading(false);
    setMessages((prev) => {
      if (amend && prev.length && prev[prev.length - 1].role === "user") {
        const next = prev.slice(0, -1);
        next.push({ ...prev[prev.length - 1], text, timestamp: new Date().toISOString() });
        return next;
      }
      return [...prev, { id: nextMsgId(), role: "user", text, timestamp: new Date().toISOString() }];
    });
    setBusy(true);
    busyRef.current = true;
    setAgentStatus("thinking");
    processTimer.start();
    const controller = new AbortController();
    processTimer.requestController.current = controller;

    // Balasan pendek langsung muncul setelah pesan user diterima. Ini tetap
    // dipisah dari jawaban utama agar user melihat ManOs sudah mulai bekerja,
    // termasuk untuk request backend yang sangat cepat.
    const quickAckText = pickQuickAck(text, tone);
    const quickAckId = nextMsgId();
    setMessages((prev) => [
      ...prev,
      {
        id: quickAckId,
        role: "assistant",
        text: quickAckText,
        refs: [],
        quickAck: true,
        timestamp: new Date().toISOString(),
      },
    ]);
    const quickAckVoiceTimer = window.setTimeout(() => {
      if (quickAckGenerationRef.current !== requestGeneration || !busyRef.current) return;
      if (!suppressVoiceOutput && voiceOutputEnabled && ttsSupported) {
        flashSpeaking(quickAckText, { lang: detectSpeechLang(quickAckText) });
      }
    }, 250);

    let turn;

    try {
      const aiResponse = await askChiefAgentAI(
        text,
        tone,
        {
          emails: [],
          documents: [],
          calendar: [],
        },
        sessionId,
        { signal: controller.signal },
      );
      turn = buildTurnFromAIResponse(text, aiResponse);
    } catch (err) {
      const wasAborted = err.name === "AbortError";
      if (wasAborted && suppressAbortMessageRef.current) {
        // Dibatalkan otomatis oleh request internal terbaru. Jangan tampilkan
        // apa pun; request berikutnya yang akan menjawab. busy sengaja
        // dibiarkan true, handleSend berikutnya yang akan meng-setBusy(false).
        suppressAbortMessageRef.current = false;
        processTimer.finish();
        return;
      }
      console.warn("ManOs backend is unavailable:", err.message);
      turn = buildTurnFromAIResponse(text, {
        capability: "General",
        department: null,
        agent: "ManOs",
        objectives: wasAborted ? ["Stop the active process"] : ["Reach the ManOs backend"],
        tasks: wasAborted ? ["Cancel active request"] : ["Call backend API", "Report connection error"],
        actionType: null,
        resultText: wasAborted
          ? "Process stopped. You can send a new instruction anytime."
          : `ManOs backend is unavailable: ${err.message}. Check backend connectivity and try again.`,
        memoryProposal: null,
        aiSource: wasAborted ? "user-stopped" : "backend-error",
      });
    } finally {
      window.clearTimeout(quickAckVoiceTimer);
      processTimer.finish();
    }

    setAiSource(turn.aiSource);
    setCurrentTurn(turn);
    setActiveDepartment(turn.department);

    const assistantText =
      tone === "santai" && turn.goal.capability !== "General"
        ? turn.resultText.replace(/^Saya/, "Oke, aku")
        : turn.resultText;

    const assistantMsg = {
      id: nextMsgId(),
      role: "assistant",
      text: assistantText,
      refs: turn.refs,
      memoryProposal: turn.memoryProposal
        ? { ...turn.memoryProposal, resolved: false }
        : null,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, assistantMsg]);
    if (suppressVoiceOutput || quietForExternalMedia(turn.actionType)) {
      stopSpeaking();
      setVoiceReading(false);
      setAgentStatus("idle");
    } else {
      flashSpeaking(assistantText, { lang: detectSpeechLang(assistantText) });
    }

    addAudit(
      "info",
      `${turn.goal.id}: "${turn.goal.title}" -> Department: ${
        turn.department || "General"
      } / Agent: ${turn.goal.agent} (source: ${turn.aiSource})`
    );

    if (turn.approvalRequired) {
      addAudit(
        "info",
        `Waiting for approval for action related to Goal ${turn.goal.id}.`
      );
      setPendingApproval({
        actionType: turn.actionType,
        goalTitle: turn.goal.title,
        pendingChange: turn.pendingChange,
      });
    }
    busyRef.current = false;
    setBusy(false);
  }

  async function handleAttachFile(file) {
    if (!file) return;
    setBusy(true);
    busyRef.current = true;
    setAgentStatus("thinking");

    const userMsg = {
      id: nextMsgId(),
      role: "user",
      text: `Attach file: ${file.name}`,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);

    try {
      const result = await uploadAttachment(sessionId, file);
      const assistantText = result.resultText || `File ${file.name} has been attached.`;
      setMessages((prev) => [
        ...prev,
        {
          id: nextMsgId(),
          role: "assistant",
          text: assistantText,
          refs: [],
          timestamp: new Date().toISOString(),
        },
      ]);
      addAudit("info", `Attachment saved as context: ${file.name}`);
      flashSpeaking(assistantText);
    } catch (err) {
      const assistantText = `Failed to attach file: ${err.message}`;
      setMessages((prev) => [
        ...prev,
        {
          id: nextMsgId(),
          role: "assistant",
          text: assistantText,
          refs: [],
          timestamp: new Date().toISOString(),
        },
      ]);
      addAudit("warning", `Attachment failed: ${err.message}`);
      flashSpeaking(assistantText);
    } finally {
      busyRef.current = false;
      setBusy(false);
      setAgentStatus("idle");
    }
  }

  async function handleApprove() {
    if (!pendingApproval || approving) return;
    const { actionType, goalTitle, pendingChange } = pendingApproval;

    setApproving(true);
    setBusy(true);
    busyRef.current = true;
    setAgentStatus("thinking");
    if (quietForExternalMedia(actionType)) {
      stopSpeaking();
      setVoiceReading(false);
      setVoiceCaptureStopSignal((value) => value + 1);
    }

    let confirmText;
    try {
      const result = await executeApprovedAction(actionType, pendingChange?.actionPayload || {});
      confirmText = result.resultText || `Approved. Action related to "${goalTitle}" has been executed.`;
      addAudit("approved", `Action "${actionType}" approved and executed.`);
    } catch (err) {
      confirmText = `Approval received, but action "${goalTitle}" failed to execute: ${err.message}`;
      addAudit("rejected", `Action "${actionType}" failed to execute: ${err.message}`);
    }

    setMessages((prev) => [
      ...prev,
      {
        id: nextMsgId(),
        role: "assistant",
        text: confirmText,
        refs: [],
        timestamp: new Date().toISOString(),
      },
    ]);
    if (quietForExternalMedia(actionType)) {
      stopSpeaking();
      setVoiceReading(false);
      setAgentStatus("idle");
    } else {
      flashSpeaking(confirmText);
    }
    setPendingApproval(null);
    setApproving(false);
    busyRef.current = false;
    setBusy(false);
  }

  function handleReject() {
    if (!pendingApproval || approving) return;
    const { actionType, goalTitle } = pendingApproval;
    const cancelText = `Understood. I have cancelled the action related to "${goalTitle}". Let me know if you want an alternative approach.`;
    setMessages((prev) => [
      ...prev,
      {
        id: nextMsgId(),
        role: "assistant",
        text: cancelText,
        refs: [],
        timestamp: new Date().toISOString(),
      },
    ]);
    flashSpeaking(cancelText);
    addAudit("rejected", `Action "${actionType}" rejected by user.`);
    setPendingApproval(null);
  }

  function reApprovalAccept(text) {
    return /^\s*(?:setuju|ya|iya|ok|oke|lanjut|approve|approved|setujui)\b/i.test(text || "");
  }

  function reApprovalReject(text) {
    return /^\s*(?:tolak|batal|batalkan|jangan|tidak|nggak|gak|ga|reject)\b/i.test(text || "");
  }

  function handleSaveMemory(msgId, shouldSave) {
    setMessages((prev) =>
      prev.map((m) => {
        if (m.id !== msgId || !m.memoryProposal) return m;
        return {
          ...m,
          memoryProposal: { ...m.memoryProposal, resolved: true, saved: shouldSave },
        };
      })
    );
    const msg = messages.find((m) => m.id === msgId);
    const proposal = msg?.memoryProposal;
    if (shouldSave && proposal) {
      const pendingId = `pending-mem-${nextAuditId()}`;
      setMemory((prev) => [...prev, { id: pendingId, label: proposal.label, value: proposal.value }]);
      saveMemoryEntry(sessionId, proposal.label, proposal.value)
        .then((saved) => {
          setMemory((prev) => prev.map((entry) => (entry.id === pendingId ? saved : entry)));
        })
        .catch((err) => console.warn("Failed to save memory to backend:", err.message));
      addAudit("approved", `New memory saved: "${proposal.value}"`);
    } else if (proposal) {
      addAudit("rejected", `New memory rejected: "${proposal.value}"`);
    }
  }

  return {
    messages,
    memory,
    auditLog,
    activeDepartment,
    currentTurn,
    pendingApproval,
    approving,
    tone,
    setTone,
    rightTab,
    setRightTab,
    busy,
    aiSource,
    skills,
    systemStatus,
    agentStatus,
    processState: processTimer.processState,
    voiceReading,
    voiceOutputEnabled,
    voiceCaptureStopSignal,
    ttsSupported,
    setVoiceOutput,
    toggleVoiceOutput,
    handleStopVoiceReading,
    handleVoiceStopCommand,
    handleContinueProcess,
    handleStopProcess,
    handleSend,
    handleAttachFile,
    handleApprove,
    handleReject,
    handleSaveMemory,
  };
}
