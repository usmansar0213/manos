import React from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import ContextPanel from "./components/ContextPanel.jsx";
import ApprovalModal from "./components/ApprovalModal.jsx";
import { useManosChat } from "./hooks/useManosChat.js";

// Composition root: all chat/voice/approval state and orchestration lives in
// useManosChat(); this component only wires that state to the presentational
// panels (Sidebar/ChatPanel/ContextPanel/ApprovalModal).
export default function App() {
  const chat = useManosChat();

  return (
    <div className="app-shell">
      <Sidebar
        activeDepartment={chat.activeDepartment}
        skills={chat.skills}
        tone={chat.tone}
        onToneChange={chat.setTone}
        voiceOutputEnabled={chat.voiceOutputEnabled}
        onVoiceOutputChange={(next) => chat.setVoiceOutput(next, next)}
        ttsSupported={chat.ttsSupported}
        systemStatus={chat.systemStatus}
      />
      <ChatPanel
        messages={chat.messages}
        onSend={chat.handleSend}
        onAttachFile={chat.handleAttachFile}
        onSaveMemory={chat.handleSaveMemory}
        busy={chat.busy}
        processState={chat.processState}
        onStopProcess={chat.handleStopProcess}
        onContinueProcess={chat.handleContinueProcess}
        voiceReading={chat.voiceReading}
        aiSource={chat.aiSource}
        agentStatus={chat.agentStatus}
        voiceOutputEnabled={chat.voiceOutputEnabled}
        onToggleVoiceOutput={chat.toggleVoiceOutput}
        onStopVoiceReading={chat.handleStopVoiceReading}
        onVoiceStopCommand={chat.handleVoiceStopCommand}
        voiceCaptureStopSignal={chat.voiceCaptureStopSignal}
        ttsSupported={chat.ttsSupported}
        tone={chat.tone}
      />
      <ContextPanel
        turn={chat.currentTurn}
        memory={chat.memory}
        auditLog={chat.auditLog}
        activeTab={chat.rightTab}
        onTabChange={chat.setRightTab}
      />
      <ApprovalModal
        pending={chat.pendingApproval}
        approving={chat.approving}
        onApprove={chat.handleApprove}
        onReject={chat.handleReject}
      />
    </div>
  );
}
