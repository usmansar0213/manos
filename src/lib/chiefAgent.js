import { requiresApproval, APPROVAL_REQUIRED_ACTIONS as ACTION_TYPES_SAFE } from "./approvalPolicy";

let goalCounter = 1;

function nextGoalId() {
  return `GOAL-${String(goalCounter++).padStart(4, "0")}`;
}

/**
 * Escape/sanitize text to remove control characters and normalize whitespace.
 * Handles mixed charset/mojibake issues from API responses.
 */
function sanitizeResponseText(text) {
  if (!text || typeof text !== "string") return "";
  
  // Remove control characters (keep newlines)
  let cleaned = text.replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g, " ");
  
  // Normalize multiple spaces/newlines
  cleaned = cleaned.replace(/\n\s*\n/g, "\n");
  cleaned = cleaned.replace(/[ \t]+/g, " ");
  
  // Trim each line and the overall text
  cleaned = cleaned
    .split("\n")
    .map(line => line.trim())
    .join("\n")
    .trim();
  
  return cleaned;
}

export function buildTurnFromAIResponse(text, aiResponse) {
  const capability = aiResponse.capability || "General";
  const actionType = ACTION_TYPES_SAFE.includes(aiResponse.actionType) ? aiResponse.actionType : null;

  const goal = {
    id: nextGoalId(),
    title: sanitizeResponseText(text),
    capability,
    department: aiResponse.department || null,
    agent: aiResponse.agent || "Chief Agent",
    createdAt: new Date().toISOString(),
  };

  return {
    goal,
    objectives: aiResponse.objectives || [],
    tasks: aiResponse.tasks || [],
    approvalRequired: requiresApproval(actionType),
    actionType,
    department: aiResponse.department || null,
    agent: aiResponse.agent || "Chief Agent",
    resultText: sanitizeResponseText(aiResponse.resultText || "(No response from backend.)"),
    refs: aiResponse.refs || [],
    pendingChange: aiResponse.actionPayload ? { actionPayload: aiResponse.actionPayload } : null,
    memoryProposal: aiResponse.memoryProposal || null,
    aiSource: aiResponse.aiSource || "backend",
  };
}
