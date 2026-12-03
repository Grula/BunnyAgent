import { api, ApiError } from "./client";

export type HooksScope = "user" | "project";

export interface HooksFile {
  scope: HooksScope;
  path: string;
  exists: boolean;
  text: string;
}

export interface HookInfo {
  event: string;
  matcher: string;
  command: string;
  timeout: number;
  source: HooksScope;
}

export interface HooksState {
  workspace: string;
  events: string[];
  files: HooksFile[];
  hooks: HookInfo[];
  problems: string[];
}

export function getHooks(workspace?: string): Promise<HooksState> {
  const query = workspace ? `?workspace=${encodeURIComponent(workspace)}` : "";
  return api.get(`/hooks${query}`);
}

/** Save one hooks file; empty text deletes it. A rejected file throws with its problems. */
export function saveHooks(scope: HooksScope, text: string, workspace?: string): Promise<HooksState> {
  return api.put("/hooks", { scope, text, workspace: workspace || null });
}

/** The problems a failed save reported, one per line. */
export function hookProblems(err: unknown): string[] {
  if (err instanceof ApiError) {
    const detail = err.data && err.data.detail;
    if (Array.isArray(detail)) {
      return detail.map((item) => (typeof item === "string" ? item : String(item?.msg ?? JSON.stringify(item))));
    }
  }
  return [err instanceof Error ? err.message : String(err)];
}
