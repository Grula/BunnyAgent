// @vitest-environment jsdom
// The plan the agent asks the user to approve (exit_plan_mode) shows as Markdown with
// the approve / keep planning choices and a box for feedback.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MessageItem, type ChatMessage } from "./MessageItem";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const plan: ChatMessage = {
  id: "in-p1",
  role: "user_input",
  content: "## Add the flag\n\n1. Change `app.py`\n2. Run the tests",
  confirm_id: "p1",
  options: ["Approve and start", "Keep planning"],
  input_kind: "plan",
};

describe("plan approval card", () => {
  it("shows the plan as Markdown and sends the choice", async () => {
    const answer = vi.fn();
    await act(async () => root.render(<MessageItem item={plan} onUserInput={answer} />));
    expect(container.querySelector("h2")?.textContent).toBe("Add the flag");
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(container.textContent).toContain("Or tell the agent what to change in the plan");

    const approve = Array.from(container.querySelectorAll("button")).find((b) => b.textContent === "Approve and start");
    await act(async () => approve!.click());
    expect(answer).toHaveBeenCalledWith("p1", "Approve and start");
  });

  it("folds the plan away once answered", async () => {
    await act(async () =>
      root.render(<MessageItem item={{ ...plan, confirmed: true, input_answer: "Approve and start" }} />),
    );
    expect(container.querySelector("h2")).toBeNull();
    expect(container.textContent).toContain("Answered: Approve and start");
  });
});
