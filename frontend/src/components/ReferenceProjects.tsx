import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BookOpen, FolderOpen, Plus, X } from "lucide-react";
import { getSession, listWorkspaces, updateSession, type Session, type WorkspaceInfo } from "../api/sessions";
import { cn } from "../lib/cn";
import DirectoryPicker from "./DirectoryPicker";

interface Props {
  session: Session;
  /** The chat's own workspace: it can't be a reference of itself. */
  workspace: string;
  onUpdated: (session: Session) => void;
}

function folderName(path: string): string {
  return path.replace(/\/+$/, "").split("/").pop() || path;
}

/**
 * Read-only reference projects for a chat: other folders the agents study and learn
 * from, but never change (core/agent/reference_projects.py on the server).
 */
export default function ReferenceProjects({ session, workspace, onUpdated }: Props) {
  const [open, setOpen] = useState(false);
  const [showPicker, setShowPicker] = useState(false);
  const [workspaces, setWorkspaces] = useState<WorkspaceInfo[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [menuPosition, setMenuPosition] = useState({ top: 0, left: 0 });
  const references = session.reference_paths ?? [];

  // The session in hand may be stale (another tab changed it) or minimal (a chat opened
  // from search results has no reference_paths): load the server's list when the chat
  // changes and whenever the menu opens.
  const sessionId = session.session_id;
  const known = session.reference_paths;
  const refresh = () => {
    getSession(sessionId)
      .then((fresh) => {
        if (JSON.stringify(fresh.reference_paths ?? []) !== JSON.stringify(known ?? [])) onUpdated(fresh);
      })
      .catch(() => {});
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { setError(""); if (known === undefined) refresh(); }, [sessionId]);
  useEffect(() => {
    if (!open) return;
    listWorkspaces().then(setWorkspaces).catch(() => {});
    refresh();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useLayoutEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const rect = ref.current?.getBoundingClientRect();
      if (!rect) return;
      const width = Math.min(340, window.innerWidth * 0.9);
      setMenuPosition({ top: rect.bottom + 4, left: Math.max(0, Math.min(rect.left, window.innerWidth - width)) });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const handler = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node) && !menuRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open]);

  // The PATCH replaces the whole list, so the change is applied to the server's current
  // list, not to the copy in hand: nothing another tab added is dropped.
  const save = async (change: (current: string[]) => string[]) => {
    setSaving(true);
    setError("");
    try {
      const current = (await getSession(sessionId)).reference_paths ?? [];
      onUpdated(await updateSession(sessionId, { reference_paths: change(current) }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const suggestions = workspaces.filter(
    (item) => !item.hidden && item.workspace !== workspace && !references.includes(item.workspace),
  );

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen(!open)}
        title={"Reference projects: other folders the agents may read and learn from, never change"}
        className={cn(
          "flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-medium transition-colors",
          "bg-[var(--bg-tertiary)] border border-[var(--border)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]",
          references.length > 0 ? "text-[var(--brand)]" : "text-[var(--text-secondary)]",
        )}
      >
        <BookOpen size={12} />
        <span className="hidden sm:inline">{"References"}</span>
        {references.length > 0 && (
          <span className="inline-flex items-center justify-center min-w-[16px] h-[16px] px-1 rounded-full text-[9px] font-bold leading-none bg-[var(--brand)]/10">
            {references.length}
          </span>
        )}
      </button>

      {open && createPortal(
        <div
          ref={menuRef}
          style={{ top: menuPosition.top, left: menuPosition.left, maxHeight: `calc(100dvh - ${menuPosition.top}px - 8px)` }}
          className={cn(
            "fixed z-50 w-[min(340px,90vw)] overflow-y-auto",
            "bg-[var(--bg-secondary)] border border-[var(--border)] rounded-lg shadow-[var(--shadow-lg)] py-1 animate-fade-in",
          )}
        >
          <div className="px-3 pt-1.5 pb-1 text-[11px] text-[var(--text-tertiary)]">
            {"Projects the agents may read and learn from for this chat. They are never changed."}
          </div>
          {references.length === 0 && (
            <div className="px-3 py-1.5 text-xs text-[var(--text-tertiary)]">{"No reference projects yet."}</div>
          )}
          {references.map((path) => (
            <div key={path} className="flex items-center gap-2 px-3 py-1.5 text-xs text-[var(--text-secondary)]">
              <BookOpen size={12} className="shrink-0 text-[var(--brand)]" />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-[var(--text-primary)]">{folderName(path)}</div>
                <div className="truncate text-[10px] text-[var(--text-tertiary)]" title={path}>{path}</div>
              </div>
              <button
                type="button"
                disabled={saving}
                aria-label={`Remove ${folderName(path)}`}
                title={"Remove"}
                onClick={() => save((current) => current.filter((item) => item !== path))}
                className="rounded p-1 text-[var(--text-tertiary)] hover:bg-[var(--bg-tertiary)] hover:text-[var(--text-primary)]"
              >
                <X size={12} />
              </button>
            </div>
          ))}
          {error && <div role="alert" className="px-3 py-1.5 text-[11px] text-[var(--danger,#ef4444)]">{error}</div>}
          {suggestions.length > 0 && (
            <>
              <div className="border-t border-[var(--border)] my-1" />
              <div className="px-3 pt-1 pb-0.5 text-[10px] uppercase tracking-wide text-[var(--text-tertiary)]">{"Add a workspace"}</div>
              {suggestions.map((item) => (
                <button
                  key={item.workspace}
                  disabled={saving}
                  onClick={() => save((current) => [...current.filter((p) => p !== item.workspace), item.workspace])}
                  className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-left text-[var(--text-secondary)] hover:bg-[var(--bg-tertiary)]"
                >
                  <FolderOpen size={12} />
                  <span className="flex-1 truncate" title={item.workspace}>{folderName(item.workspace)}</span>
                </button>
              ))}
            </>
          )}
          <div className="border-t border-[var(--border)] my-1" />
          <button
            disabled={saving}
            onClick={() => { setOpen(false); setShowPicker(true); }}
            className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-left text-[var(--text-tertiary)] hover:bg-[var(--bg-tertiary)] hover:text-[var(--text-primary)]"
          >
            <Plus size={12} /><span>{"Choose directory…"}</span>
          </button>
        </div>,
        document.body,
      )}

      <DirectoryPicker
        open={showPicker}
        onClose={() => setShowPicker(false)}
        onSelect={(path) => { setShowPicker(false); setOpen(true); void save((current) => [...current.filter((p) => p !== path), path]); }}
      />
    </div>
  );
}
