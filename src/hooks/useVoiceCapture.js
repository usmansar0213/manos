import { useEffect, useRef, useState } from "react";
import { transcribeAudio } from "../lib/aiClient.js";

const VOICE_CAPTURE_AUTO_START_KEY = "manos.voiceCaptureAutoStart";
const WAKE_COMMAND_PROMPT = 'Start command with "Manos" and end with "ya/ok/go/gass/yo"...';

// Continuous mic capture state machine used by the chat composer.
//
// Alur: startVoiceCapture() (klik mic) -> beginRecordingSegment() ->
// monitorTick() mendeteksi jeda bicara -> stop segmen -> transkrip -> submit
// -> mulai segmen berikutnya. Sesi mic tetap hidup sampai pengguna klik stop.
export function useVoiceCapture({
  busy,
  voiceReading,
  onStopVoiceReading,
  onVoiceStopCommand,
  setInputValue,
  submit,
  stopSignal = 0,
}) {
  const speechRecognitionRef = useRef(null);
  const recognitionRestartTimerRef = useRef(0);
  const recognitionWatchdogRef = useRef(0);
  const ignoreRecognitionEndRef = useRef(false);
  const liveVoiceTextRef = useRef("");
  const commandActiveRef = useRef(false);
  const commandSubmittedRef = useRef(false);
  const lastSubmittedCommandRef = useRef({ text: "", at: 0 });
  const mediaRecorderRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const audioContextRef = useRef(null);
  const analyserRef = useRef(null);
  const animationFrameRef = useRef(0);
  const voiceChunksRef = useRef([]);
  const speechSeenRef = useRef(false);
  const lastSpeechAtRef = useRef(0);
  const startedAtRef = useRef(0);
  const maxRecordingTimerRef = useRef(0);
  const phaseRef = useRef("idle"); // "idle" | "recognizing" | "recording" | "transcribing" | "paused"
  const manualStopRef = useRef(false);
  const sessionActiveRef = useRef(false);
  const busyRef = useRef(false);
  const voiceReadingRef = useRef(false);
  const autoStartAttemptedRef = useRef(false);
  const [recording, setRecording] = useState(false);
  const [micStatus, setMicStatus] = useState("");
  const [micLevel, setMicLevel] = useState(0);

  useEffect(() => {
    busyRef.current = busy;
    if (!busy && sessionActiveRef.current && phaseRef.current === "paused" && !voiceReading && !document.hidden) {
      scheduleRealtimeResume(WAKE_COMMAND_PROMPT, 150);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);

  useEffect(() => {
    return () => endVoiceSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (autoStartAttemptedRef.current) return;
    if (window.localStorage.getItem(VOICE_CAPTURE_AUTO_START_KEY) !== "true") return;
    if (busy || voiceReading || recording || document.hidden) return;

    autoStartAttemptedRef.current = true;
    const timer = window.setTimeout(() => {
      if (busyRef.current || voiceReadingRef.current || sessionActiveRef.current || document.hidden) {
        autoStartAttemptedRef.current = false;
        return;
      }
      setMicStatus("Reconnecting microphone...");
      startVoiceCapture({ autoStart: true });
    }, 700);

    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, voiceReading, recording]);

  useEffect(() => {
    if (!stopSignal) return;
    endVoiceSession();
    setMicStatus("Microphone stopped to keep media audio clear.");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stopSignal]);

  useEffect(() => {
    if (!sessionActiveRef.current) return;
    voiceReadingRef.current = voiceReading;
    if (voiceReading) {
      pauseRecordingForVoiceOutput();
      return;
    }
    if (phaseRef.current === "paused" && !busyRef.current) {
      resumeAfterVoiceOutput(WAKE_COMMAND_PROMPT, 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voiceReading]);

  useEffect(() => {
    voiceReadingRef.current = voiceReading;
  }, [voiceReading]);

  useEffect(() => {
    function stopWhenPageLeavesFocus() {
      if (!sessionActiveRef.current) return;
      endVoiceSession();
      setMicStatus("Microphone turned off because the ManOs tab is not active.");
    }

    function handleVisibilityChange() {
      if (document.hidden) stopWhenPageLeavesFocus();
    }

    window.addEventListener("blur", stopWhenPageLeavesFocus);
    window.addEventListener("pagehide", stopWhenPageLeavesFocus);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      window.removeEventListener("blur", stopWhenPageLeavesFocus);
      window.removeEventListener("pagehide", stopWhenPageLeavesFocus);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function getRecorderMimeType() {
    if (typeof MediaRecorder === "undefined") return "";
    if (MediaRecorder.isTypeSupported?.("audio/webm;codecs=opus")) return "audio/webm;codecs=opus";
    if (MediaRecorder.isTypeSupported?.("audio/webm")) return "audio/webm";
    return "";
  }

  function getSpeechRecognitionConstructor() {
    return window.SpeechRecognition || window.webkitSpeechRecognition || null;
  }

  // Menutup sesi mic sepenuhnya: stop recorder (kalau masih ada), stop
  // semua track mikrofon, tutup AudioContext, reset semua state/refs.
  function endVoiceSession() {
    sessionActiveRef.current = false;
    phaseRef.current = "idle";
    if (recognitionRestartTimerRef.current) window.clearTimeout(recognitionRestartTimerRef.current);
    if (recognitionWatchdogRef.current) window.clearInterval(recognitionWatchdogRef.current);
    recognitionRestartTimerRef.current = 0;
    recognitionWatchdogRef.current = 0;
    ignoreRecognitionEndRef.current = true;
    if (speechRecognitionRef.current) {
      try {
        speechRecognitionRef.current.stop();
      } catch {
        // diamkan -- recognition mungkin sudah berhenti
      }
    }
    speechRecognitionRef.current = null;
    liveVoiceTextRef.current = "";
    commandActiveRef.current = false;
    commandSubmittedRef.current = false;
    if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
    if (maxRecordingTimerRef.current) window.clearTimeout(maxRecordingTimerRef.current);
    animationFrameRef.current = 0;
    maxRecordingTimerRef.current = 0;

    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = null;
      try {
        recorder.stop();
      } catch {
        // diamkan -- kita sedang menutup paksa
      }
    }
    mediaRecorderRef.current = null;

    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
    if (audioContextRef.current && audioContextRef.current.state !== "closed") {
      audioContextRef.current.close().catch(() => {});
    }
    audioContextRef.current = null;
    analyserRef.current = null;

    manualStopRef.current = false;
    setRecording(false);
    setMicLevel(0);
    setMicStatus("");
  }

  // Klik tombol mic saat sedang berjalan = user ingin menyudahi manual sekarang juga.
  function stopVoiceCapture() {
    manualStopRef.current = true;
    window.localStorage.setItem(VOICE_CAPTURE_AUTO_START_KEY, "false");
    if (phaseRef.current === "recognizing") {
      endVoiceSession();
      return;
    }
    if (phaseRef.current === "recording" && mediaRecorderRef.current?.state !== "inactive") {
      stopRecordingSegment();
      return;
    }
    endVoiceSession();
  }

  function stopRecordingSegment() {
    const recorder = mediaRecorderRef.current;
    if (!recorder || recorder.state === "inactive") return;
    if (maxRecordingTimerRef.current) window.clearTimeout(maxRecordingTimerRef.current);
    maxRecordingTimerRef.current = 0;
    phaseRef.current = "transcribing";
    recorder.stop();
    setMicStatus("Transcribing voice...");
  }

  function pauseRecordingForVoiceOutput() {
    if (!sessionActiveRef.current || phaseRef.current === "paused") return;
    if (maxRecordingTimerRef.current) window.clearTimeout(maxRecordingTimerRef.current);
    maxRecordingTimerRef.current = 0;

    ignoreRecognitionEndRef.current = true;
    if (speechRecognitionRef.current) {
      speechRecognitionRef.current.onresult = null;
      speechRecognitionRef.current.onerror = null;
      speechRecognitionRef.current.onend = null;
      try {
        speechRecognitionRef.current.stop();
      } catch {
        // diamkan -- recognition sedang dijeda agar tidak menangkap suara speaker
      }
    }
    speechRecognitionRef.current = null;

    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.onstop = null;
      try {
        recorder.stop();
      } catch {
        // diamkan -- recorder sedang dijeda agar tidak menangkap suara speaker
      }
    }
    mediaRecorderRef.current = null;
    voiceChunksRef.current = [];
    phaseRef.current = "paused";
    setRecording(true);
    setMicLevel(0);
    setMicStatus("Microphone paused while ManOs is speaking...");
  }

  function continueVoiceSession(status = "Waiting for your next voice input...") {
    if (!sessionActiveRef.current || manualStopRef.current) {
      endVoiceSession();
      return;
    }
    if ((busyRef.current && !onVoiceStopCommand) || voiceReadingRef.current) {
      phaseRef.current = "paused";
      setRecording(true);
      setMicLevel(0);
      setMicStatus(
        voiceReadingRef.current
          ? "Microphone paused while ManOs is speaking..."
          : "Microphone waiting for ManOs to finish processing..."
      );
      return;
    }
    setMicStatus(status);
    if (getSpeechRecognitionConstructor()) {
      beginRealtimeRecognition(status);
    } else {
      beginRecordingSegment();
    }
  }

  function isLikelyNoisyTranscript(text) {
    const value = String(text || "").trim();
    if (!value) return true;
    const nonLatinChars = value.match(/[^\u0000-\u024F\s.,!?;:'"()/%+-]/g) || [];
    const words = value.split(/\s+/).filter(Boolean);
    const shortForeignFragments = value.match(/\b(?:porque|porque|because|sık|çok|다음날|아침|теркай|wakkan|privat|con\s+el)\b/gi) || [];
    return (
      (nonLatinChars.length >= 3 && words.length >= 8) ||
      shortForeignFragments.length >= 2 ||
      value.length > 140
    );
  }

  function extractGuardedVoiceCommand(text) {
    const value = String(text || "").trim();
    const match = value.match(/^(?:manos|manus)\b[\s,.:;-]*(.*?)[\s,.:;-]*\b(?:ya|ok|go|gass|yo)\b[\s.!?]*$/i);
    if (!match) return null;
    const command = match[1].replace(/^[\s,.:;-]+|[\s,.:;-]+$/g, "").trim();
    return command || null;
  }

  function normalizeVoiceText(text) {
    return String(text || "").replace(/\s+/g, " ").trim();
  }

  function collapseRepeatedTranscript(text) {
    const words = normalizeVoiceText(text).split(/\s+/).filter(Boolean);
    if (words.length < 4 || words.length % 2 !== 0) return normalizeVoiceText(text);
    const half = words.length / 2;
    const first = words.slice(0, half).join(" ").toLowerCase();
    const second = words.slice(half).join(" ").toLowerCase();
    return first === second ? words.slice(0, half).join(" ") : normalizeVoiceText(text);
  }

  function isStopVoiceCommand(text) {
    return /^\s*(?:manos|manus)?[\s,.:;-]*(?:stop|berhenti|hentikan|batal|batalkan)[\s.!?]*$/i.test(text || "");
  }

  function triggerStopVoiceCommand() {
    commandSubmittedRef.current = true;
    ignoreRecognitionEndRef.current = true;
    setInputValue("");
    setMicStatus('"stop" command received.');
    if (onVoiceStopCommand) onVoiceStopCommand();
    endVoiceSession();
  }

  function canResumeRealtimeRecognition() {
    return (
      sessionActiveRef.current &&
      !manualStopRef.current &&
      (!busyRef.current || Boolean(onVoiceStopCommand)) &&
      !voiceReadingRef.current &&
      !document.hidden &&
      Boolean(getSpeechRecognitionConstructor())
    );
  }

  function scheduleRealtimeResume(status = WAKE_COMMAND_PROMPT, delayMs = 250) {
    if (!canResumeRealtimeRecognition()) return;
    if (recognitionRestartTimerRef.current) window.clearTimeout(recognitionRestartTimerRef.current);
    recognitionRestartTimerRef.current = window.setTimeout(() => {
      recognitionRestartTimerRef.current = 0;
      if (!canResumeRealtimeRecognition()) return;
      if (phaseRef.current === "recognizing" && speechRecognitionRef.current) return;
      beginRealtimeRecognition(status);
    }, delayMs);
  }

  function resumeAfterVoiceOutput(status = WAKE_COMMAND_PROMPT, delayMs = 0) {
    if (
      !sessionActiveRef.current ||
      manualStopRef.current ||
      (busyRef.current && !onVoiceStopCommand) ||
      voiceReadingRef.current ||
      document.hidden
    ) return;
    if (getSpeechRecognitionConstructor()) {
      scheduleRealtimeResume(status, delayMs);
      return;
    }

    if (recognitionRestartTimerRef.current) window.clearTimeout(recognitionRestartTimerRef.current);
    recognitionRestartTimerRef.current = window.setTimeout(() => {
      recognitionRestartTimerRef.current = 0;
      if (
        !sessionActiveRef.current ||
        manualStopRef.current ||
        (busyRef.current && !onVoiceStopCommand) ||
        voiceReadingRef.current ||
        document.hidden
      ) return;
      if (phaseRef.current === "recording" && mediaRecorderRef.current?.state !== "inactive") return;
      continueVoiceSession(status);
    }, delayMs);
  }

  function startRecognitionWatchdog() {
    if (recognitionWatchdogRef.current || !getSpeechRecognitionConstructor()) return;
    recognitionWatchdogRef.current = window.setInterval(() => {
      if (!canResumeRealtimeRecognition()) return;
      if (phaseRef.current !== "recognizing" || !speechRecognitionRef.current) {
        scheduleRealtimeResume(WAKE_COMMAND_PROMPT, 100);
      }
    }, 1200);
  }

  function updateRealtimeCommand(rawText) {
    if (commandSubmittedRef.current) return true;

    const value = normalizeVoiceText(rawText);
    if (!value) return false;

    if (isStopVoiceCommand(value)) {
      triggerStopVoiceCommand();
      return true;
    }

    const wakeMatch = value.match(/\b(?:manos|manus)\b/i);
    if (!commandActiveRef.current && !wakeMatch) {
      setInputValue("");
      setMicStatus(WAKE_COMMAND_PROMPT);
      return false;
    }

    commandActiveRef.current = true;
    const afterWake = wakeMatch ? value.slice(wakeMatch.index + wakeMatch[0].length) : value;
    const cleaned = afterWake.replace(/^[\s,.:;-]+/, "");
    const endMatch = cleaned.match(/\b(?:ya|ok|go|gass|yo)\b/i);
    const visibleCommand = collapseRepeatedTranscript(endMatch ? cleaned.slice(0, endMatch.index) : cleaned);

    setInputValue(visibleCommand);
    setMicStatus(endMatch ? `Sending: ${visibleCommand}` : 'Dictating in real time until ending word: "ya", "ok", "go", "gass", or "yo"...');

    if (!endMatch || !visibleCommand) return false;

    if (isStopVoiceCommand(visibleCommand)) {
      triggerStopVoiceCommand();
      return true;
    }

    const now = Date.now();
    if (
      lastSubmittedCommandRef.current.text === visibleCommand &&
      now - lastSubmittedCommandRef.current.at < 3000
    ) {
      commandSubmittedRef.current = true;
      setInputValue("");
      return true;
    }

    commandSubmittedRef.current = true;
    lastSubmittedCommandRef.current = { text: visibleCommand, at: now };
    ignoreRecognitionEndRef.current = true;
    if (speechRecognitionRef.current) {
      speechRecognitionRef.current.onresult = null;
      speechRecognitionRef.current.onerror = null;
      speechRecognitionRef.current.onend = null;
    }

    submit(visibleCommand, { amend: false });
    liveVoiceTextRef.current = "";
    commandActiveRef.current = false;
    setInputValue("");
    phaseRef.current = "paused";
    ignoreRecognitionEndRef.current = true;
    if (speechRecognitionRef.current) {
      try {
        speechRecognitionRef.current.stop();
      } catch {
        // diamkan -- recognition mungkin sudah berhenti setelah submit
      }
    }
    speechRecognitionRef.current = null;
    scheduleRealtimeResume('Say "stop" to halt the current process...', 250);
    return true;
  }

  function beginRealtimeRecognition(status = WAKE_COMMAND_PROMPT) {
    const SpeechRecognition = getSpeechRecognitionConstructor();
    if (!SpeechRecognition) {
      beginRecordingSegment();
      return;
    }
    if (!sessionActiveRef.current || manualStopRef.current) {
      endVoiceSession();
      return;
    }
    if ((busyRef.current && !onVoiceStopCommand) || voiceReadingRef.current || document.hidden) {
      phaseRef.current = "paused";
      setRecording(true);
      setMicLevel(0);
      setMicStatus(
        voiceReadingRef.current
          ? "Microphone paused while ManOs is speaking..."
          : "Microphone waiting for ManOs to become active again..."
      );
      scheduleRealtimeResume(status, 500);
      return;
    }
    if (speechRecognitionRef.current && phaseRef.current === "recognizing") {
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = "id-ID";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    ignoreRecognitionEndRef.current = false;
    liveVoiceTextRef.current = "";
    commandActiveRef.current = false;
    speechRecognitionRef.current = recognition;
    commandSubmittedRef.current = false;
    phaseRef.current = "recognizing";
    setRecording(true);
    setMicLevel(0.35);
    setMicStatus(status);

    recognition.onresult = (event) => {
      let transcript = "";
      for (let index = 0; index < event.results.length; index += 1) {
        transcript += `${event.results[index][0]?.transcript || ""} `;
      }
      liveVoiceTextRef.current = normalizeVoiceText(transcript);
      updateRealtimeCommand(liveVoiceTextRef.current);
    };

    recognition.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        window.localStorage.setItem(VOICE_CAPTURE_AUTO_START_KEY, "false");
      }
      setMicStatus(`Speech recognition failed: ${event.error || "unknown"}.`);
    };

    recognition.onend = () => {
      if (speechRecognitionRef.current === recognition) speechRecognitionRef.current = null;
      if (ignoreRecognitionEndRef.current || !sessionActiveRef.current || manualStopRef.current) return;
      scheduleRealtimeResume(WAKE_COMMAND_PROMPT, document.hidden ? 800 : 250);
    };

    try {
      recognition.start();
    } catch {
      setMicStatus("Speech recognition is not ready, switching to post-pause transcription mode.");
      beginRecordingSegment();
    }
  }

  // Mulai merekam satu segmen ucapan di atas stream mikrofon yang sudah aktif.
  function beginRecordingSegment() {
    const stream = mediaStreamRef.current;
    if (!stream) return;
    if (voiceReadingRef.current) {
      phaseRef.current = "paused";
      setRecording(true);
      setMicLevel(0);
      setMicStatus("Microphone paused while ManOs is speaking...");
      return;
    }

    const mimeType = getRecorderMimeType();
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    voiceChunksRef.current = [];
    speechSeenRef.current = false;
    lastSpeechAtRef.current = 0;
    startedAtRef.current = Date.now();
    manualStopRef.current = false;

    recorder.ondataavailable = (event) => {
      if (event.data?.size) voiceChunksRef.current.push(event.data);
    };
    recorder.onstop = () => handleRecordingStopped(recorder, mimeType);

    mediaRecorderRef.current = recorder;
    recorder.start(250);
    phaseRef.current = "recording";
    setRecording(true);
    setMicStatus("Listening...");

    if (maxRecordingTimerRef.current) window.clearTimeout(maxRecordingTimerRef.current);
    maxRecordingTimerRef.current = window.setTimeout(() => stopRecordingSegment(), 16000);
  }

  // Sesudah satu segmen berhenti: transkrip dan kirim sebagai perintah baru.
  async function handleRecordingStopped(recorder, mimeType) {
    if (mediaRecorderRef.current === recorder) mediaRecorderRef.current = null;
    const chunks = voiceChunksRef.current;
    const recordedMimeType = recorder.mimeType || mimeType || "audio/webm";
    const wasManualStop = manualStopRef.current;
    manualStopRef.current = false;

    if (!chunks.length) {
      setMicStatus("No voice captured.");
      if (wasManualStop) {
        endVoiceSession();
      } else {
        continueVoiceSession();
      }
      return;
    }

    try {
      const text = (await transcribeAudio(new Blob(chunks, { type: recordedMimeType }))).trim();
      if (!text) {
        setMicStatus("Voice was not clear enough.");
        if (wasManualStop) {
          endVoiceSession();
        } else {
          continueVoiceSession();
        }
        return;
      }

      if (isLikelyNoisyTranscript(text)) {
        setMicStatus("Voice transcript is unclear, skipping.");
        if (wasManualStop) {
          endVoiceSession();
        } else {
          continueVoiceSession();
        }
        return;
      }

      if (isStopVoiceCommand(text)) {
        triggerStopVoiceCommand();
        return;
      }

      const guardedCommand = extractGuardedVoiceCommand(text);
      if (!guardedCommand) {
        setInputValue("");
        setMicStatus('Speak with this format: "Manos ... ya/ok/go/gass/yo".');
        if (wasManualStop) {
          endVoiceSession();
        } else {
          continueVoiceSession('Waiting for command: "Manos ... ya/ok/go/gass/yo".');
        }
        return;
      }

      setInputValue(guardedCommand);
      if (isStopVoiceCommand(guardedCommand)) {
        triggerStopVoiceCommand();
        return;
      }
      setMicStatus(`Sending: ${guardedCommand}`);
      submit(guardedCommand, { amend: false });

      if (wasManualStop) {
        endVoiceSession();
      } else {
        continueVoiceSession();
      }
    } catch (error) {
      setMicStatus(error.message || "Voice transcription failed.");
      if (wasManualStop) {
        endVoiceSession();
      } else {
        continueVoiceSession();
      }
    }
  }

  // Loop pemantauan level mic untuk mendeteksi jeda bicara -> stop segmen.
  function monitorTick() {
    const analyser = analyserRef.current;
    if (!analyser) return;

    const data = new Uint8Array(analyser.fftSize);
    // Dipangkas 50% (dari 1200ms) -- jeda antara berhenti bicara dan mulai
    // ditranskrip terasa terlalu lama. Jangan dipangkas lebih jauh dari ini:
    // di bawah ~500-600ms mudah salah deteksi jeda natural di tengah kalimat
    // sebagai akhir ucapan.
    const silenceDelayMs = 600;
    const minimumListenMs = 700;
    const speechThreshold = 0.02;

    analyser.getByteTimeDomainData(data);
    let sum = 0;
    for (const sample of data) {
      const value = (sample - 128) / 128;
      sum += value * value;
    }
    const volume = Math.sqrt(sum / data.length);
    const now = Date.now();
    setMicLevel(Math.min(1, volume * 8));

    if (phaseRef.current === "recording") {
      if (volume > speechThreshold) {
        speechSeenRef.current = true;
        lastSpeechAtRef.current = now;
        setMicStatus("Hearing voice...");
      } else if (speechSeenRef.current) {
        setMicStatus("Waiting for speaking pause...");
      } else {
        setMicStatus("Listening...");
      }

      if (
        speechSeenRef.current &&
        now - startedAtRef.current > minimumListenMs &&
        lastSpeechAtRef.current &&
        now - lastSpeechAtRef.current > silenceDelayMs
      ) {
        stopRecordingSegment();
      }
    }

    if (phaseRef.current !== "idle") {
      animationFrameRef.current = requestAnimationFrame(monitorTick);
    }
  }

  async function startVoiceCapture({ autoStart = false } = {}) {
    if (busy || recording) return;
    window.localStorage.setItem(VOICE_CAPTURE_AUTO_START_KEY, "true");
    if (getSpeechRecognitionConstructor()) {
      if (voiceReading && onStopVoiceReading) {
        onStopVoiceReading();
        voiceReadingRef.current = false;
      }
      setInputValue("");
      sessionActiveRef.current = true;
      voiceReadingRef.current = false;
      startRecognitionWatchdog();
      beginRealtimeRecognition();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setMicStatus("This browser does not support voice input.");
      return;
    }

    try {
      if (voiceReading && onStopVoiceReading) {
        onStopVoiceReading();
        voiceReadingRef.current = false;
      }
      setInputValue("");
      setMicStatus("Requesting microphone access...");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      const audioContext = new AudioContextClass();
      if (audioContext.state === "suspended") {
        await audioContext.resume();
      }
      const source = audioContext.createMediaStreamSource(stream);
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);

      mediaStreamRef.current = stream;
      audioContextRef.current = audioContext;
      analyserRef.current = analyser;

      sessionActiveRef.current = true;
      beginRecordingSegment();
      if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
      animationFrameRef.current = requestAnimationFrame(monitorTick);
    } catch (error) {
      endVoiceSession();
      if (autoStart || error?.name === "NotAllowedError") {
        window.localStorage.setItem(VOICE_CAPTURE_AUTO_START_KEY, "false");
      }
      setMicStatus(error?.name === "NotAllowedError" ? "Microphone access was denied." : "Microphone is unavailable.");
    }
  }

  return { recording, micStatus, micLevel, startVoiceCapture, stopVoiceCapture };
}
