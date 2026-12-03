// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ChatInput from "./ChatInput";
import { allCommands } from "../lib/slashCommands";

const commands = allCommands([{ name: "review", description: "Review a file", argument_hint: "<file>", source: "project" }]);
const base = { sending: false, replaying: false, onAbort: () => {}, onFileUpload: () => {}, onFilePaste: () => {}, onDelegateOpen: () => {} };

let container: HTMLDivElement;
let root: Root;
const box = () => container.querySelector<HTMLTextAreaElement>('[aria-label="Message"]')!;
const menu = () => container.querySelector('[aria-label="Commands"]');
const options = () => [...container.querySelectorAll('[role="option"]')].map((o) => o.textContent);
const selected = () => container.querySelector('[aria-selected="true"]')?.textContent;
async function type(value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box(), value);
    box().dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function key(k: string) {
  await act(async () => { box().dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); });
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); });

describe("the slash-command menu", () => {
  it("opens on / and narrows as the name is typed", async () => {
    await act(async () => root.render(<ChatInput {...base} onSend={vi.fn()} commands={commands} />));
    expect(menu()).toBeNull();
    await type("/");
    expect(options().length).toBe(commands.length);
    await type("/rev");
    expect(options()).toEqual(["/review<file>Review a fileproject"]);
    await type("/review src/app.py");
    expect(menu()).toBeNull(); // typing the arguments
  });

  it("runs a command without arguments on Enter", async () => {
    const send = vi.fn();
    await act(async () => root.render(<ChatInput {...base} onSend={send} commands={commands} />));
    await type("/ne");
    await key("Enter");
    expect(send).toHaveBeenCalledWith("/new");
    expect(box().value).toBe("");
  });

  it("completes a command that takes arguments, then sends it", async () => {
    const send = vi.fn();
    await act(async () => root.render(<ChatInput {...base} onSend={send} commands={commands} />));
    await type("/mod");
    await key("Tab");
    expect(box().value).toBe("/model ");
    expect(send).not.toHaveBeenCalled();
    await type("/model flash");
    await key("Enter");
    expect(send).toHaveBeenCalledWith("/model flash");
  });

  it("moves with the arrow keys and closes on Escape", async () => {
    const send = vi.fn();
    await act(async () => root.render(<ChatInput {...base} onSend={send} commands={commands} />));
    await type("/");
    expect(selected()).toContain("/new");
    await key("ArrowDown");
    expect(selected()).toContain("/clear");
    await key("ArrowUp");
    await key("ArrowUp");
    expect(selected()).toContain("/review"); // wraps to the last one
    await key("Escape");
    expect(menu()).toBeNull();
    await key("Enter"); // a plain "/" message now
    expect(send).toHaveBeenCalledWith("/");
  });

  it("stays away without commands", async () => {
    await act(async () => root.render(<ChatInput {...base} onSend={vi.fn()} />));
    await type("/");
    expect(menu()).toBeNull();
  });
});
