// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HooksPanel, { HOOKS_EXAMPLE } from "./HooksPanel";
import * as api from "../api/hooks";

vi.mock("../api/hooks", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api/hooks")>();
  return { ...real, getHooks: vi.fn(), saveHooks: vi.fn() };
});
vi.mock("./ui/Toast", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const userText = '{"hooks": {"Stop": [{"hooks": [{"command": "make test"}]}]}}\n';
const state = (userFile: string, projectFile = ""): api.HooksState => ({
  workspace: "/home/me/project",
  events: ["PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop", "SubagentStop"],
  files: [
    { scope: "user", path: "/home/me/.bunnyagent/hooks.json", exists: !!userFile, text: userFile },
    { scope: "project", path: "/home/me/project/.bunnyagent/hooks.json", exists: !!projectFile, text: projectFile },
  ],
  hooks: userFile ? [{ event: "Stop", matcher: "", command: "make test", timeout: 60, source: "user" }] : [],
  problems: [],
});

let container: HTMLDivElement;
let root: Root;
const button = (text: string) => [...container.querySelectorAll("button")].find((b) => b.textContent?.includes(text));
const editor = () => container.querySelector<HTMLTextAreaElement>('[aria-label="Hooks file"]')!;
async function click(text: string) { await act(async () => button(text)!.click()); }
async function type(value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(editor(), value);
    editor().dispatchEvent(new Event("input", { bubbles: true }));
  });
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.resetAllMocks();
  vi.mocked(api.getHooks).mockResolvedValue(state(userText));
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); });

describe("HooksPanel", () => {
  it("shows your hooks file and the hooks that run", async () => {
    await act(async () => root.render(<HooksPanel />));
    expect(editor().value).toBe(userText);
    expect(container.textContent).toContain("/home/me/.bunnyagent/hooks.json");
    expect(container.querySelector('[aria-label="Active hooks"]')?.textContent).toContain("make test");
    expect(button("Save")!.disabled).toBe(true); // nothing changed yet
  });

  it("switches to the project's file", async () => {
    await act(async () => root.render(<HooksPanel />));
    await click("One project");
    expect(editor().value).toBe("");
    expect(container.textContent).toContain("/home/me/project/.bunnyagent/hooks.json");
    expect(container.textContent).toContain("(not created yet)");
    await click("Start from the example");
    expect(editor().value).toBe(HOOKS_EXAMPLE);
    vi.mocked(api.saveHooks).mockResolvedValue(state(userText, HOOKS_EXAMPLE));
    await click("Save");
    expect(api.saveHooks).toHaveBeenCalledWith("project", HOOKS_EXAMPLE, "/home/me/project");
  });

  it("lists the problems of a file the server refused", async () => {
    const { ApiError } = await import("../api/client");
    vi.mocked(api.saveHooks).mockRejectedValue(
      new ApiError("[...]", 422, { detail: ["unknown event 'Nope' (use one of PreToolUse, ...)"] }),
    );
    await act(async () => root.render(<HooksPanel />));
    await type('{"Nope": []}');
    await click("Save");
    expect(container.querySelector('[aria-label="Problems"]')?.textContent).toContain("unknown event 'Nope'");
    await click("Undo changes");
    expect(editor().value).toBe(userText);
  });

  it("keeps the example a valid hooks file", () => {
    const parsed = JSON.parse(HOOKS_EXAMPLE);
    expect(Object.keys(parsed.hooks)).toEqual(["PostToolUse", "PreToolUse"]);
  });
});
