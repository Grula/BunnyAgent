/**
 * Slash commands of the chat composer. The built-ins act in the browser (switch the
 * model, compact, start a chat ...). Custom commands (api/commands.ts) are sent as typed
 * and the server expands them into their prompt (core/agent/commands.py).
 */
import type { CustomCommand } from "../api/commands";

export interface SlashCommand {
  name: string;
  description: string;
  /** Shown after the name, e.g. "<model>"; a command with one takes arguments. */
  argumentHint?: string;
  source: "builtin" | "user" | "project";
}

export const BUILTIN_COMMANDS: SlashCommand[] = [
  { name: "new", description: "Start a new chat", source: "builtin" },
  { name: "clear", description: "Start a new chat (this one stays in the list)", source: "builtin" },
  { name: "compact", description: "Compact this chat's history to free context", source: "builtin" },
  { name: "model", argumentHint: "[name]", description: "Switch the model, or show the current one", source: "builtin" },
  { name: "agent", argumentHint: "[name]", description: "Switch the agent, or list them", source: "builtin" },
  { name: "effort", argumentHint: "[level]", description: "Set the reasoning effort", source: "builtin" },
  { name: "plan", argumentHint: "[on|off]", description: "Plan first: research only, then a plan to approve", source: "builtin" },
  { name: "goal", argumentHint: "[objective]", description: "Set a goal for this chat", source: "builtin" },
  { name: "stop", description: "Stop the running agent", source: "builtin" },
  { name: "export", description: "Download this chat as Markdown", source: "builtin" },
  { name: "hooks", description: "Open Settings → Hooks", source: "builtin" },
  { name: "commands", description: "How to add your own commands", source: "builtin" },
];

const BUILTIN_NAMES = new Set(BUILTIN_COMMANDS.map((c) => c.name));

/** Built-ins first; a custom command named like a built-in is left out (the built-in runs). */
export function allCommands(custom: CustomCommand[]): SlashCommand[] {
  return [
    ...BUILTIN_COMMANDS,
    ...custom
      .filter((c) => !BUILTIN_NAMES.has(c.name))
      .map((c) => ({
        name: c.name,
        description: c.description,
        argumentHint: c.argument_hint || undefined,
        source: c.source,
      })),
  ];
}

/** The command name being typed ("/mo" → "mo"), or null when the box is not a command name yet. */
export function slashQuery(input: string): string | null {
  const match = input.match(/^\/([\w:.-]*)$/);
  return match ? match[1] : null;
}

/** Commands whose name starts with the query, then those that contain it. */
export function matchCommands(query: string, commands: SlashCommand[]): SlashCommand[] {
  const q = query.toLowerCase();
  const starts = commands.filter((c) => c.name.toLowerCase().startsWith(q));
  const contains = commands.filter((c) => !c.name.toLowerCase().startsWith(q) && c.name.toLowerCase().includes(q));
  return [...starts, ...contains];
}

/** `/name args` → its parts, or null (a path such as "/etc/hosts" is no command). */
export function parseSlash(text: string): { name: string; args: string } | null {
  const match = text.trim().match(/^\/([A-Za-z0-9][\w:.-]*)(?:\s+([\s\S]*))?$/);
  return match ? { name: match[1], args: (match[2] || "").trim() } : null;
}

export function isBuiltin(name: string): boolean {
  return BUILTIN_NAMES.has(name);
}

/**
 * The one item a user means by `query`: an exact match (ignoring case), else the only
 * item containing it. Otherwise the candidates, so the caller can say which.
 */
export function pickByName<T>(
  query: string,
  items: T[],
  names: (item: T) => string[],
): { match?: T; candidates: T[] } {
  const q = query.trim().toLowerCase();
  if (!q) return { candidates: [] };
  const exact = items.find((item) => names(item).some((n) => n.toLowerCase() === q));
  if (exact) return { match: exact, candidates: [exact] };
  const partial = items.filter((item) => names(item).some((n) => n.toLowerCase().includes(q)));
  return partial.length === 1 ? { match: partial[0], candidates: partial } : { candidates: partial };
}
