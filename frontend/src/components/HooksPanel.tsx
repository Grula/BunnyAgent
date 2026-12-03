import { useCallback, useEffect, useState } from "react";
import { Check, FileCode2, FolderOpen, Globe, RotateCcw } from "lucide-react";
import { Button, Input } from "./ui";
import { toast } from "./ui/Toast";
import { cn } from "../lib/cn";
import * as hooksApi from "../api/hooks";
import type { HooksScope, HooksState } from "../api/hooks";

/** A starting point: format Python files after an edit, refuse force pushes. */
export const HOOKS_EXAMPLE = `{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "edit|write",
        "hooks": [
          {
            "type": "command",
            "command": "jq -r .tool_input.file_path | grep '\\\\.py$' | xargs -r ruff format",
            "timeout": 30
          }
        ]
      }
    ],
    "PreToolUse": [
      {
        "matcher": "bash",
        "hooks": [
          {
            "type": "command",
            "command": "jq -r .tool_input.command | grep -q 'push --force' && { echo 'No force pushes' >&2; exit 2; } || true"
          }
        ]
      }
    ]
  }
}
`;

const SCOPES: { id: HooksScope; label: string; hint: string; icon: React.ReactNode }[] = [
  { id: "user", label: "All projects", hint: "Your own hooks, for every chat.", icon: <Globe size={14} /> },
  {
    id: "project",
    label: "One project",
    hint: "Kept in the project folder: anyone who opens the project in BunnyAgent runs them.",
    icon: <FolderOpen size={14} />,
  },
];

export default function HooksPanel() {
  const [state, setState] = useState<HooksState | null>(null);
  const [scope, setScope] = useState<HooksScope>("user");
  const [workspace, setWorkspace] = useState("");
  const [text, setText] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const fileOf = (s: HooksState | null, which: HooksScope) => s?.files.find((f) => f.scope === which);

  const load = useCallback(async (folder?: string, which: HooksScope = scope) => {
    setLoading(true);
    try {
      const next = await hooksApi.getHooks(folder);
      setState(next);
      setWorkspace(next.workspace);
      setText(fileOf(next, which)?.text ?? "");
      setProblems(next.problems);
    } catch (err) {
      setProblems(hooksApi.hookProblems(err));
    } finally {
      setLoading(false);
    }
  }, [scope]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const switchScope = (next: HooksScope) => {
    setScope(next);
    setText(fileOf(state, next)?.text ?? "");
  };

  const save = async () => {
    setSaving(true);
    try {
      const next = await hooksApi.saveHooks(scope, text, scope === "project" ? workspace : undefined);
      setState(next);
      setText(fileOf(next, scope)?.text ?? "");
      setProblems(next.problems);
      toast.success(text.trim() ? "Hooks saved" : "Hooks file removed");
    } catch (err) {
      setProblems(hooksApi.hookProblems(err));
    } finally {
      setSaving(false);
    }
  };

  const file = fileOf(state, scope);
  const changed = text !== (file?.text ?? "");

  return (
    <div className="space-y-4">
      <div className="bg-[var(--bg-secondary)] border border-[var(--border)] rounded-xl p-4 sm:p-5 space-y-4">
        <div className="space-y-1">
          <h2 className="text-sm font-semibold text-[var(--text-primary)]">Hooks</h2>
          <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
            Your own shell commands at fixed points of a run: before a tool runs (PreToolUse, which can block it),
            after it ran (PostToolUse), when you send a message (UserPromptSubmit) and when an agent or a helper is
            about to finish (Stop, SubagentStop). Each command gets the event as JSON on stdin and runs in the
            project folder. Exit code 2 blocks, with stderr as the reason. The format is the same as Claude Code's
            hooks setting; tool names are BunnyAgent's (edit, write, bash, …).
          </p>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="Which hooks file">
          {SCOPES.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => switchScope(s.id)}
              aria-pressed={scope === s.id}
              className={cn(
                "flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                scope === s.id
                  ? "border-[var(--brand)] text-[var(--brand)] bg-[var(--bg-primary)]"
                  : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-tertiary)]",
              )}
            >
              {s.icon}
              {s.label}
            </button>
          ))}
        </div>
        <p className="text-xs text-[var(--text-tertiary)]">{SCOPES.find((s) => s.id === scope)?.hint}</p>

        {scope === "project" && (
          <div className="flex flex-col sm:flex-row gap-2 sm:items-end">
            <div className="flex-1 min-w-0">
              <Input
                label="Project folder"
                value={workspace}
                onChange={(e) => setWorkspace(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") load(workspace, "project");
                }}
              />
            </div>
            <Button variant="secondary" onClick={() => load(workspace, "project")} disabled={loading}>
              Open
            </Button>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs text-[var(--text-tertiary)] min-w-0">
            <FileCode2 size={12} className="shrink-0" />
            <span className="font-mono truncate" title={file?.path}>{file?.path ?? "…"}</span>
            {file && !file.exists && <span className="shrink-0">(not created yet)</span>}
          </div>
          <textarea
            aria-label="Hooks file"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={HOOKS_EXAMPLE}
            spellCheck={false}
            rows={16}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg-primary)] px-3 py-2 font-mono text-xs text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)] focus:outline-none focus:border-[var(--brand)]"
          />
        </div>

        {problems.length > 0 && (
          <ul className="space-y-1 rounded-lg border border-[var(--warning-border)] bg-[var(--warning-bg)] px-3 py-2 text-xs text-[var(--warning)]" aria-label="Problems">
            {problems.map((p, i) => <li key={i}>{p}</li>)}
          </ul>
        )}

        <div className="flex flex-wrap gap-2">
          <Button variant="brand" onClick={save} disabled={saving || loading || !changed}>
            <Check size={15} />
            {saving ? "Saving…" : "Save"}
          </Button>
          {!text.trim() && (
            <Button variant="secondary" onClick={() => setText(HOOKS_EXAMPLE)}>
              Start from the example
            </Button>
          )}
          {changed && (
            <Button variant="ghost" onClick={() => { setText(file?.text ?? ""); setProblems(state?.problems ?? []); }}>
              <RotateCcw size={14} />
              Undo changes
            </Button>
          )}
        </div>
      </div>

      <div className="bg-[var(--bg-secondary)] border border-[var(--border)] rounded-xl p-4 sm:p-5 space-y-2">
        <h3 className="text-xs font-semibold text-[var(--text-secondary)]">Active in {state?.workspace ?? "…"}</h3>
        {state && state.hooks.length === 0 && <p className="text-xs text-[var(--text-tertiary)]">No hooks are set.</p>}
        <ul className="space-y-1.5" aria-label="Active hooks">
          {state?.hooks.map((h, i) => (
            <li key={i} className="text-xs flex flex-wrap items-baseline gap-x-2 gap-y-0.5 min-w-0">
              <span className="font-medium text-[var(--text-primary)]">{h.event}</span>
              {h.matcher && h.matcher !== "*" && <span className="font-mono text-[var(--brand)]">{h.matcher}</span>}
              <span className="text-[var(--text-tertiary)]">{h.source === "user" ? "all projects" : "this project"}</span>
              <code className="font-mono text-[var(--text-secondary)] break-all basis-full">{h.command}</code>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
