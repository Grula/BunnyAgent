import { describe, expect, it, vi } from "vitest";
import { runBuiltinCommand, type CommandActions } from "./runSlashCommand";

function actions(over: Partial<CommandActions> = {}): CommandActions {
  return {
    hasChat: true,
    running: false,
    newChat: vi.fn(),
    compact: vi.fn(async () => {}),
    currentModel: "deepseek-flash",
    models: [
      { id: "deepseek-flash", provider: "deepseek" },
      { id: "deepseek-pro", provider: "deepseek" },
      { id: "qwen3-coder", provider: "local" },
    ],
    setModel: vi.fn(),
    currentAgent: "general",
    agents: [{ name: "general", display_name: "General Assistant" }, { name: "engineer", display_name: "Software Engineer" }],
    setAgent: vi.fn(),
    currentEffort: "medium",
    efforts: ["low", "medium", "high"],
    setEffort: vi.fn(),
    planMode: false,
    setPlanMode: vi.fn(),
    goal: vi.fn(),
    stop: vi.fn(),
    exportChat: vi.fn(),
    openSettings: vi.fn(),
    notify: { info: vi.fn(), success: vi.fn(), error: vi.fn() },
    ...over,
  };
}

describe("built-in slash commands", () => {
  it("switches the model by a unique part of its name, with its provider", async () => {
    const a = actions();
    await runBuiltinCommand("model", "qwen", a);
    expect(a.setModel).toHaveBeenCalledWith("qwen3-coder", "local");
    await runBuiltinCommand("model", "deepseek", a);
    expect(a.setModel).toHaveBeenCalledTimes(1);
    expect(a.notify.error).toHaveBeenCalledWith('"deepseek" matches several models: deepseek-flash, deepseek-pro');
    await runBuiltinCommand("model", "", a);
    expect(a.notify.info).toHaveBeenCalledWith("Model: deepseek-flash", { description: "/model <name> switches it" });
  });

  it("switches the agent by name or display name", async () => {
    const a = actions();
    await runBuiltinCommand("agent", "software engineer", a);
    expect(a.setAgent).toHaveBeenCalledWith("engineer");
    await runBuiltinCommand("agent", "nobody", a);
    expect(a.notify.error).toHaveBeenCalledWith('No agent matches "nobody"');
  });

  it("sets an effort the model offers, and lists them otherwise", async () => {
    const a = actions();
    await runBuiltinCommand("effort", "HIGH", a);
    expect(a.setEffort).toHaveBeenCalledWith("high");
    await runBuiltinCommand("effort", "max", a);
    expect(a.setEffort).toHaveBeenCalledTimes(1);
    expect(a.notify.info).toHaveBeenCalledWith("Effort: medium", { description: "Choose one of: low, medium, high" });
  });

  it("toggles plan mode, or sets it", async () => {
    const a = actions({ planMode: true });
    await runBuiltinCommand("plan", "", a);
    await runBuiltinCommand("plan", "on", a);
    expect(a.setPlanMode).toHaveBeenNthCalledWith(1, false);
    expect(a.setPlanMode).toHaveBeenNthCalledWith(2, true);
  });

  it("compacts only an idle chat", async () => {
    const busy = actions({ running: true });
    await runBuiltinCommand("compact", "", busy);
    expect(busy.compact).not.toHaveBeenCalled();
    const idle = actions();
    await runBuiltinCommand("compact", "", idle);
    expect(idle.compact).toHaveBeenCalled();
  });

  it("explains which commands need a chat on the start screen", async () => {
    const a = actions({ hasChat: false });
    for (const name of ["compact", "goal", "stop", "export"]) await runBuiltinCommand(name, "", a);
    expect(a.notify.info).toHaveBeenCalledTimes(4);
    expect(a.compact).not.toHaveBeenCalled();
    await runBuiltinCommand("model", "pro", a); // works before the chat starts
    expect(a.setModel).toHaveBeenCalledWith("deepseek-pro", "deepseek");
  });

  it("stops, exports, starts a chat and opens hooks", async () => {
    const a = actions({ running: true });
    for (const name of ["stop", "export", "new", "clear", "hooks"]) await runBuiltinCommand(name, "", a);
    expect(a.stop).toHaveBeenCalled();
    expect(a.exportChat).toHaveBeenCalled();
    expect(a.newChat).toHaveBeenCalledTimes(2);
    expect(a.openSettings).toHaveBeenCalledWith("hooks");
    await runBuiltinCommand("goal", "ship it", a);
    expect(a.goal).toHaveBeenCalledWith("ship it");
  });
});
