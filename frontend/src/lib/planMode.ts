/**
 * Plan mode, switched per chat: the agent only reads and researches, then asks
 * the user to approve a plan before it changes anything (backend:
 * core/agent/plan_mode.py). It rides along with every prompt of that chat until
 * the user approves a plan or switches it off. Kept like composer drafts: browser
 * storage is a convenience, and an in-memory copy keeps it working without it.
 */

const PREFIX = "bunny_plan_mode:";
/** The start screen's composer, before the chat exists. */
export const NEW_CHAT_KEY = "new-chat";
const memory = new Map<string, boolean>();

export function loadPlanMode(key: string): boolean {
  const known = memory.get(key);
  if (known !== undefined) return known;
  let on = false;
  try {
    on = localStorage.getItem(PREFIX + key) === "1";
  } catch {
    /* storage unavailable: off */
  }
  memory.set(key, on);
  return on;
}

export function savePlanMode(key: string, on: boolean): void {
  memory.set(key, on);
  try {
    if (on) localStorage.setItem(PREFIX + key, "1");
    else localStorage.removeItem(PREFIX + key);
  } catch {
    /* storage unavailable: the in-memory copy still works */
  }
}
