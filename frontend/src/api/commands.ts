import { api } from "./client";

/** A custom slash command: a Markdown prompt in ~/.bunnyagent/commands or the project's. */
export interface CustomCommand {
  name: string;
  description: string;
  argument_hint: string;
  source: "user" | "project";
}

export function listCommands(sessionId?: string): Promise<CustomCommand[]> {
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return api.get(`/commands${query}`);
}
