// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "../api/sessions";
import ReferenceProjects from "./ReferenceProjects";

const updateSession = vi.fn();
const getSession = vi.fn();

vi.mock("../api/sessions", () => ({
  listWorkspaces: vi.fn().mockResolvedValue([
    { workspace: "/projects/app", session_count: 3, hidden: false },
    { workspace: "/projects/lib-a", session_count: 1, hidden: false },
    { workspace: "/projects/lib-b", session_count: 1, hidden: false },
  ]),
  updateSession: (...args: unknown[]) => updateSession(...args),
  getSession: (...args: unknown[]) => getSession(...args),
}));
vi.mock("./DirectoryPicker", () => ({ default: () => null }));

const session = (reference_paths?: string[]): Session => ({
  session_id: "s1", title: "", workspace: "/projects/app", model: "", provider: "", agent: "engineer",
  active_branch: "main", history_searchable: true, reference_paths, created_at: null, updated_at: null,
});

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  updateSession.mockReset();
  getSession.mockReset();
});
afterEach(() => { document.body.innerHTML = ""; });

async function openMenu(inHand: Session, onUpdated = vi.fn()) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => root.render(<ReferenceProjects session={inHand} workspace="/projects/app" onUpdated={onUpdated} />));
  await act(async () => host.querySelector("button")!.click());
  return { host, onUpdated };
}

const buttons = () => [...document.body.querySelectorAll("button")];

it("counts the references and adds another workspace, never the chat's own", async () => {
  getSession.mockResolvedValue(session(["/projects/lib-a"]));
  updateSession.mockResolvedValue(session(["/projects/lib-a", "/projects/lib-b"]));
  const { host, onUpdated } = await openMenu(session(["/projects/lib-a"]));

  expect(host.querySelector("button")!.textContent).toContain("1");
  const addable = buttons().filter((b) => b.textContent?.startsWith("lib-") || b.textContent === "app");
  expect(addable.map((b) => b.textContent)).toEqual(["lib-b"]);  // app is the workspace, lib-a is attached

  await act(async () => addable[0].click());
  expect(updateSession).toHaveBeenCalledWith("s1", { reference_paths: ["/projects/lib-a", "/projects/lib-b"] });
  expect(onUpdated).toHaveBeenLastCalledWith(session(["/projects/lib-a", "/projects/lib-b"]));
});

it("changes the server's current list, not a stale copy", async () => {
  // Another tab attached lib-x; the session in hand still says only lib-a.
  getSession.mockResolvedValue(session(["/projects/lib-a", "/projects/lib-x"]));
  updateSession.mockResolvedValue(session(["/projects/lib-a", "/projects/lib-x", "/projects/lib-b"]));
  const { onUpdated } = await openMenu(session(["/projects/lib-a"]));

  expect(onUpdated).toHaveBeenCalledWith(session(["/projects/lib-a", "/projects/lib-x"]));  // refreshed on open
  await act(async () => buttons().find((b) => b.textContent === "lib-b")!.click());
  expect(updateSession).toHaveBeenCalledWith("s1", {
    reference_paths: ["/projects/lib-a", "/projects/lib-x", "/projects/lib-b"],
  });
});

it("loads the list for a chat opened without it (search results)", async () => {
  getSession.mockResolvedValue(session(["/projects/lib-a"]));
  const onUpdated = vi.fn();
  const host = document.createElement("div");
  document.body.append(host);
  await act(async () => createRoot(host).render(
    <ReferenceProjects session={session(undefined)} workspace="/projects/app" onUpdated={onUpdated} />,
  ));
  expect(getSession).toHaveBeenCalledWith("s1");
  expect(onUpdated).toHaveBeenCalledWith(session(["/projects/lib-a"]));
});

it("removes a reference and shows the server's refusal", async () => {
  getSession.mockResolvedValue(session(["/projects/lib-a", "/projects/lib-b"]));
  updateSession.mockRejectedValue(new Error("'/projects' is the workspace or contains it"));
  await openMenu(session(["/projects/lib-a", "/projects/lib-b"]));

  await act(async () => buttons().find((b) => b.getAttribute("aria-label") === "Remove lib-a")!.click());

  expect(updateSession).toHaveBeenCalledWith("s1", { reference_paths: ["/projects/lib-b"] });
  expect(document.body.querySelector('[role="alert"]')!.textContent).toContain("contains it");
});
