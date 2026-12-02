import { describe, expect, it } from "vitest";
import { loadPlanMode, savePlanMode } from "./planMode";

describe("plan mode per chat", () => {
  it("is off until switched on, and each chat keeps its own", () => {
    expect(loadPlanMode("chat-1")).toBe(false);
    savePlanMode("chat-1", true);
    expect(loadPlanMode("chat-1")).toBe(true);
    expect(loadPlanMode("chat-2")).toBe(false);
    savePlanMode("chat-1", false);
    expect(loadPlanMode("chat-1")).toBe(false);
  });
});
