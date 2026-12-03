/**
 * What the composer's built-in slash commands do (lib/slashCommands.ts). ChatPage passes
 * the actions; this module only decides, so it can be tested without the page.
 */
import { pickByName } from "./slashCommands";

export interface Notifier {
  info: (msg: string, opts?: { description?: string }) => void;
  success: (msg: string, opts?: { description?: string }) => void;
  error: (msg: string, opts?: { description?: string }) => void;
}

export interface CommandActions {
  /** A chat is open (the start screen has none yet). */
  hasChat: boolean;
  /** An agent is working in this chat. */
  running: boolean;
  newChat: () => void;
  compact: () => Promise<void>;
  currentModel: string;
  models: { id: string; provider: string }[];
  setModel: (id: string, provider: string) => void;
  currentAgent: string;
  agents: { name: string; display_name: string }[];
  setAgent: (name: string) => void;
  currentEffort: string;
  efforts: string[];
  setEffort: (level: string) => void;
  planMode: boolean;
  setPlanMode: (on: boolean) => void;
  goal: (objective: string) => void | Promise<void>;
  stop: () => void;
  exportChat: () => void;
  openSettings: (tab: string) => void;
  notify: Notifier;
}

const COMMANDS_HELP =
  "Put a Markdown file in ~/.bunnyagent/commands (all projects) or <project>/.bunnyagent/commands: " +
  "review.md becomes /review. $ARGUMENTS in it is replaced by what you type after the command.";

function several(what: string, query: string, names: string[]): string {
  const shown = names.slice(0, 6).join(", ");
  return names.length
    ? `"${query}" matches several ${what}: ${shown}${names.length > 6 ? ", …" : ""}`
    : `No ${what.replace(/s$/, "")} matches "${query}"`;
}

export async function runBuiltinCommand(name: string, args: string, a: CommandActions): Promise<void> {
  const needsChat = ["compact", "goal", "stop", "export"];
  if (needsChat.includes(name) && !a.hasChat) {
    a.notify.info(`/${name} works once the chat has started`);
    return;
  }
  switch (name) {
    case "new":
    case "clear":
      a.newChat();
      return;
    case "compact":
      if (a.running) {
        a.notify.info("Wait for the agent to finish, or /stop it, before compacting");
        return;
      }
      await a.compact();
      return;
    case "model": {
      if (!args) {
        a.notify.info(`Model: ${a.currentModel || "the default"}`, { description: "/model <name> switches it" });
        return;
      }
      const { match, candidates } = pickByName(args, a.models, (m) => [m.id, `${m.provider}/${m.id}`]);
      if (!match) {
        a.notify.error(several("models", args, candidates.map((m) => m.id)));
        return;
      }
      a.setModel(match.id, match.provider);
      a.notify.success(`Model: ${match.id}`);
      return;
    }
    case "agent": {
      if (!args) {
        a.notify.info(`Agent: ${a.currentAgent}`, {
          description: `Agents: ${a.agents.map((x) => x.name).join(", ")}`,
        });
        return;
      }
      const { match, candidates } = pickByName(args, a.agents, (x) => [x.name, x.display_name]);
      if (!match) {
        a.notify.error(several("agents", args, candidates.map((x) => x.name)));
        return;
      }
      a.setAgent(match.name);
      a.notify.success(`Agent: ${match.display_name}`);
      return;
    }
    case "effort": {
      if (!a.efforts.length) {
        a.notify.info("This model has no reasoning-effort setting");
        return;
      }
      const level = args.toLowerCase();
      if (!level || !a.efforts.includes(level)) {
        a.notify.info(`Effort: ${a.currentEffort}`, { description: `Choose one of: ${a.efforts.join(", ")}` });
        return;
      }
      a.setEffort(level);
      a.notify.success(`Effort: ${level}`);
      return;
    }
    case "plan": {
      const wanted = args.toLowerCase();
      const on = wanted === "on" ? true : wanted === "off" ? false : !a.planMode;
      a.setPlanMode(on);
      a.notify.success(on ? "Plan mode on: the agent plans first and asks you to approve" : "Plan mode off");
      return;
    }
    case "goal":
      await a.goal(args);
      return;
    case "stop":
      if (!a.running) {
        a.notify.info("No agent is running");
        return;
      }
      a.stop();
      return;
    case "export":
      a.exportChat();
      return;
    case "hooks":
      a.openSettings("hooks");
      return;
    case "commands":
      a.notify.info("Your own commands", { description: COMMANDS_HELP });
      return;
  }
}
