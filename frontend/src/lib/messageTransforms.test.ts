import { describe, expect, it } from "vitest";
import { SSEEvent } from "../api/events";
import { ChatMessage } from "../types/ChatMessage";
import { Message } from "../api/sessions";
import { dbMessagesToChat, sseEventToMessages } from "./messageTransforms";

function resultCard(runId: number): ChatMessage {
  return {
    id: `result-${runId}`,
    role: "task_result",
    content: "Generate report",
    task_result: {
      task_id: 9,
      title: "Generate report",
      status: "done",
      run_id: runId,
    },
  };
}

function taskEvent(runId: number, summary: string): SSEEvent {
  return {
    type: "task_updated",
    timestamp: Date.now(),
    data: {
      task_id: 9,
      title: "Generate report",
      status: "done",
      run_id: runId,
      result_summary: summary,
    },
  } as SSEEvent;
}

describe("task result cards", () => {
  it("adds one card for each completion run", () => {
    const messages = [resultCard(101)];
    const updated = sseEventToMessages(taskEvent(202, "V2"), messages);

    expect(updated).toHaveLength(2);
    expect(updated[1].task_result?.run_id).toBe(202);
  });

  it("updates the matching run instead of duplicating it", () => {
    const messages = [resultCard(101), resultCard(202)];
    const updated = sseEventToMessages(taskEvent(202, "V2 verified"), messages);

    expect(updated).toHaveLength(2);
    expect(updated[1].task_result?.result_summary).toBe("V2 verified");
  });
});

describe("bash stream correlation", () => {
  const calls: ChatMessage[] = ["one", "two"].map((id) => ({
    id: `tc-${id}`, role: "tool_call", tool_call_id: id,
    content: JSON.stringify({ name: "bash", arguments: {} }),
  }));
  it("routes chunks to the matching call instead of the most recent bash", () => {
    const updated = sseEventToMessages({ type: "bash_output", timestamp: 0, data: { text: "first", tool_call_id: "one" } }, calls);
    expect(updated[0].bashStream).toBe("first");
    expect(updated[1].bashStream).toBeUndefined();
    expect(calls[0].bashStream).toBeUndefined();
  });
  it("does not route an unknown call to a different terminal", () => {
    const updated = sseEventToMessages({ type: "bash_output", timestamp: 0, data: { text: "lost", tool_call_id: "missing" } }, calls);
    expect(updated.every((call) => !call.bashStream)).toBe(true);
  });
});

describe("dbMessagesToChat handovers", () => {
  const row = (id: number, role: string, content: string): Message => ({ id, sequence: id, role, content, created_at: null });

  it("turns a saved handover brief into a folded note, not a user bubble", () => {
    const chat = dbMessagesToChat([
      row(1, "user", "speed up llama.cpp"),
      row(2, "assistant", "Software engineer is taking over."),
      row(3, "user", "[Handover] general handed this request over to you:\n\nAnalyze and speed up inference."),
      row(4, "assistant", "Let me investigate."),
    ]);
    expect(chat.map((m) => m.role)).toEqual(["user", "assistant", "auto_prompt", "assistant"]);
    expect(chat[2]).toMatchObject({ auto_prompt_title: "general handed this over", content: "Analyze and speed up inference." });
  });
});

describe("questions for the user", () => {
  it("marks a plan to approve so the card can show it as one", () => {
    const event = {
      type: "user_input_request",
      timestamp: Date.now(),
      data: { input_id: "p1", question: "## Plan\n1. Add the flag", options: ["Approve and start", "Keep planning"], kind: "plan" },
    } as SSEEvent;
    const [card] = sseEventToMessages(event, []);
    expect(card).toMatchObject({ role: "user_input", confirm_id: "p1", input_kind: "plan", content: "## Plan\n1. Add the flag" });

    const plain = sseEventToMessages({ ...event, data: { input_id: "q1", question: "Which one?" } } as SSEEvent, []);
    expect(plain[0].input_kind).toBeUndefined();
  });
});

describe("notes from the run", () => {
  it("shows a hook's notice, and nothing for an empty one", () => {
    const shown = sseEventToMessages(
      { type: "agent_info", timestamp: 0, data: { message: "🪝 PreToolUse hook blocked bash: no force pushes", hook: "PreToolUse" } },
      [],
    );
    expect(shown.map((m) => [m.role, m.content])).toEqual([["notice", "🪝 PreToolUse hook blocked bash: no force pushes"]]);
    expect(sseEventToMessages({ type: "agent_info", timestamp: 0, data: { message: " " } }, [])).toEqual([]);
  });
});

describe("context compaction", () => {
  it("shows that it happened, never the summary", () => {
    let shown: ChatMessage[] = [{ id: "a", role: "assistant", content: "Working on it." }];
    shown = sseEventToMessages({ type: "compress_start", timestamp: 0, data: {} }, shown);
    expect(shown.map((m) => m.role)).toEqual(["assistant", "compress"]);
    shown = sseEventToMessages({ type: "compress_delta", timestamp: 0, data: { text: "## 8. Next step\nDelegate..." } }, shown);
    expect(shown[1].content).toBe("");
    shown = sseEventToMessages(
      { type: "context_compressed", timestamp: 0, data: { original_count: 65, compressed_count: 8 } },
      shown,
    );
    expect(shown.map((m) => [m.role, m.content])).toEqual([
      ["assistant", "Working on it."],
      ["notice", "Context compressed: 65 → 8 messages"],
    ]);
  });

  it("shows a stored summary as a one-line note after a reload", () => {
    const stored = [{ id: 7, role: "compress", content: "[Context summary] ... ## 8. Next step ..." }] as unknown as Message[];
    expect(dbMessagesToChat(stored).map((m) => [m.role, m.content])).toEqual([["notice", "Earlier messages were compacted"]]);
  });
});
