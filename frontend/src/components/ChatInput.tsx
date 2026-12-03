import { useState, useRef, useCallback, useEffect, useLayoutEffect, type ReactNode } from "react";
import { ArrowUp, Square, Paperclip, Bot, Target, ClipboardList } from "lucide-react";
import { cn } from "../lib/cn";
import { loadDraft, saveDraft } from "../lib/composerDrafts";
import { matchCommands, slashQuery, type SlashCommand } from "../lib/slashCommands";

interface Props {
  sending: boolean;
  replaying: boolean;
  onSend: (text: string) => void;
  onAbort: () => void;
  onFileUpload: () => void;
  onFilePaste: (e: React.ClipboardEvent) => void;
  onDelegateOpen: () => void;
  showDelegate?: boolean;
  onGoalOpen?: () => void;
  hasGoal?: boolean;
  /** Pickers shown at the bottom right of the card (agent, model, effort) */
  toolbar?: ReactNode;
  /** Pending images and files, shown above the text box */
  attachments?: ReactNode;
  placeholder?: string;
  autoFocus?: boolean;
  /** Puts text into the box (e.g. a starter prompt); a new `key` replaces the text again */
  seed?: { text: string; key: number };
  /** Allow sending with an empty text box (e.g. only attachments) */
  canSendEmpty?: boolean;
  /** Keeps unsent text per key (a chat's session id): each chat gets its own draft back */
  draftKey?: string;
  /** Plan mode for the next message (lib/planMode.ts); the toggle shows only with onPlanModeChange */
  planMode?: boolean;
  onPlanModeChange?: (on: boolean) => void;
  /** Slash commands offered while the box holds "/name" (lib/slashCommands.ts) */
  commands?: SlashCommand[];
}

const PLAN_MODE_HINT =
  "Plan mode: the agent only researches, then asks you to approve a plan before it changes anything";

const MAX_INPUT_HEIGHT = 240;

const iconButton = cn(
  "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors",
  "text-[var(--text-secondary)] hover:bg-[var(--bg-tertiary)] hover:text-[var(--text-primary)]",
  "disabled:pointer-events-none disabled:opacity-40",
);

export default function ChatInput({
  sending,
  replaying,
  onSend,
  onAbort,
  onFileUpload,
  onFilePaste,
  onDelegateOpen,
  showDelegate,
  onGoalOpen,
  hasGoal,
  toolbar,
  attachments,
  placeholder = "Reply to BunnyAgent…",
  autoFocus,
  seed,
  canSendEmpty,
  draftKey,
  planMode = false,
  onPlanModeChange,
  commands,
}: Props) {
  const [input, setInput] = useState(() => (draftKey ? loadDraft(draftKey) : ""));
  // Whose draft `input` holds right now. Switching chats first swaps the text,
  // so one chat's text is never saved under another chat's key.
  const draftOwner = useRef(draftKey);
  useEffect(() => {
    if (draftOwner.current === draftKey) return;
    draftOwner.current = draftKey;
    setInput(draftKey ? loadDraft(draftKey) : "");
  }, [draftKey]);
  useEffect(() => {
    if (draftOwner.current) saveDraft(draftOwner.current, input);
  }, [input]);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isComposingRef = useRef(false);

  // Grow with the text up to MAX_INPUT_HEIGHT, and shrink back after sending.
  // A hidden box reports scrollHeight 0; leave the CSS min-height in charge then.
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    if (el.scrollHeight > 0) el.style.height = `${Math.min(el.scrollHeight, MAX_INPUT_HEIGHT)}px`;
    else el.style.height = "";
  }, [input]);

  useEffect(() => {
    if (!seed) return;
    setInput(seed.text);
    const el = inputRef.current;
    if (el) {
      el.focus();
      el.setSelectionRange(seed.text.length, seed.text.length);
    }
  }, [seed]);

  const handleSend = useCallback(() => {
    const text = input.trim();
    if (!text && !canSendEmpty) return;
    onSend(text);
    setInput("");
  }, [input, onSend, canSendEmpty]);

  // ── Slash-command menu: open while the box holds "/" and a partial command name ──
  const query = commands ? slashQuery(input) : null;
  const [menuIndex, setMenuIndex] = useState(0);
  const [menuDismissed, setMenuDismissed] = useState(false);
  const matches = query !== null && !menuDismissed && commands ? matchCommands(query, commands) : [];
  const menuOpen = matches.length > 0;
  const selected = menuOpen ? matches[Math.min(menuIndex, matches.length - 1)] : undefined;
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setMenuIndex(0);
    if (query === null) setMenuDismissed(false);
  }, [query]);
  useEffect(() => {
    const option = menuRef.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (option && typeof option.scrollIntoView === "function") option.scrollIntoView({ block: "nearest" });
  }, [menuIndex, menuOpen]);

  /** Enter on a command without arguments runs it; otherwise the name is completed for its arguments. */
  const pickCommand = useCallback(
    (command: SlashCommand, run: boolean) => {
      if (run && !command.argumentHint) {
        onSend(`/${command.name}`);
        setInput("");
        return;
      }
      setInput(`/${command.name} `);
      inputRef.current?.focus();
    },
    [onSend],
  );

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.nativeEvent.isComposing || isComposingRef.current) return;
      if (menuOpen && selected) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const step = e.key === "ArrowDown" ? 1 : -1;
          setMenuIndex((i) => (Math.min(i, matches.length - 1) + step + matches.length) % matches.length);
          return;
        }
        if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
          e.preventDefault();
          pickCommand(selected, e.key === "Enter");
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          setMenuDismissed(true);
          return;
        }
      }
      if (e.key !== "Enter" || e.shiftKey) return;
      e.preventDefault();
      handleSend();
    },
    [handleSend, menuOpen, selected, matches.length, pickCommand],
  );

  return (
    <div className="composer @container" onClick={(e) => { if (e.target === e.currentTarget) inputRef.current?.focus(); }}>
      {menuOpen && (
        <div
          ref={menuRef}
          role="listbox"
          aria-label="Commands"
          className="absolute bottom-full left-0 right-0 z-30 mb-2 max-h-72 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--bg-secondary)] p-1 shadow-lg"
        >
          {matches.map((command) => (
            <div
              key={`${command.source}:${command.name}`}
              role="option"
              aria-selected={command === selected}
              onMouseDown={(e) => {
                e.preventDefault(); // keep the focus in the text box
                pickCommand(command, true);
              }}
              onMouseEnter={() => setMenuIndex(matches.indexOf(command))}
              className={cn(
                "flex cursor-pointer items-baseline gap-2 rounded-lg px-3 py-1.5 text-sm",
                command === selected ? "bg-[var(--bg-tertiary)]" : "hover:bg-[var(--bg-tertiary)]/60",
              )}
            >
              <span className="shrink-0 font-mono font-medium text-[var(--text-primary)]">/{command.name}</span>
              {command.argumentHint && (
                <span className="shrink-0 font-mono text-xs text-[var(--text-tertiary)]">{command.argumentHint}</span>
              )}
              <span className="min-w-0 flex-1 truncate text-xs text-[var(--text-secondary)]">{command.description}</span>
              {command.source !== "builtin" && (
                <span className="shrink-0 text-[10px] uppercase tracking-wide text-[var(--text-tertiary)]">
                  {command.source === "project" ? "project" : "yours"}
                </span>
              )}
            </div>
          ))}
        </div>
      )}
      {attachments}
      <textarea
        ref={inputRef}
        value={input}
        rows={1}
        onChange={(e) => setInput(e.target.value)}
        onCompositionStart={() => {
          isComposingRef.current = true;
        }}
        onCompositionEnd={() => {
          isComposingRef.current = false;
        }}
        onKeyDown={handleKeyDown}
        onPaste={onFilePaste}
        placeholder={planMode ? "Describe the task: the agent plans it first and asks for your approval" : placeholder}
        aria-label="Message"
        disabled={replaying}
        autoFocus={autoFocus}
        className="composer__input"
      />
      {/* A narrow composer (a phone, or the chat column beside the Work panel) puts the
          pickers on their own row above the buttons; a wide one keeps a single row.
          Container queries (@lg), not viewport breakpoints: the column can be narrow
          on a wide screen. */}
      <div className="flex min-w-0 flex-wrap items-center gap-1 px-2 pb-2 @lg:flex-nowrap">
        <button
          type="button"
          onClick={onFileUpload}
          disabled={sending || replaying}
          title={"Attach file"}
          aria-label={"Attach file"}
          className={iconButton}
        >
          <Paperclip size={16} />
        </button>
        {onGoalOpen && (
          <button
            type="button"
            onClick={onGoalOpen}
            disabled={sending || replaying}
            title={hasGoal ? "Manage Goals" : "Create Goal"}
            aria-label={hasGoal ? "Manage Goals" : "Create Goal"}
            className={cn(iconButton, hasGoal && "text-[var(--brand)] hover:text-[var(--brand)]")}
          >
            <Target size={16} />
          </button>
        )}
        {showDelegate && (
          <button
            type="button"
            onClick={onDelegateOpen}
            disabled={sending || replaying}
            title={"Delegate to agent team"}
            aria-label={"Delegate to agent team"}
            className={iconButton}
          >
            <Bot size={16} />
          </button>
        )}
        {onPlanModeChange && (
          <button
            type="button"
            onClick={() => onPlanModeChange(!planMode)}
            disabled={replaying}
            aria-pressed={planMode}
            aria-label="Plan mode"
            title={planMode ? `${PLAN_MODE_HINT}. On: click to turn it off.` : PLAN_MODE_HINT}
            className={
              planMode
                ? cn(
                    "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium transition-colors",
                    "border border-[var(--brand-border)] bg-[var(--brand-bg)] text-[var(--brand)]",
                    "disabled:pointer-events-none disabled:opacity-40",
                  )
                : iconButton
            }
          >
            <ClipboardList size={16} />
            {planMode && <span>{"Plan"}</span>}
          </button>
        )}
        {toolbar && (
          <div className="order-first flex w-full min-w-0 flex-wrap items-center gap-0.5 @lg:order-none @lg:ml-auto @lg:w-auto @lg:flex-nowrap @lg:justify-end">
            {toolbar}
          </div>
        )}
        <span className={cn("ml-auto", !!toolbar && "@lg:hidden")} />
        {sending && (
          <button
            type="button"
            onClick={onAbort}
            title={"Stop"}
            aria-label={"Stop"}
            className={cn(
              "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors",
              "border border-[var(--border-strong)] text-[var(--text-primary)] hover:bg-[var(--bg-tertiary)]",
            )}
          >
            <Square size={12} fill="currentColor" />
          </button>
        )}
        <button
          type="button"
          onClick={handleSend}
          disabled={replaying || (!input.trim() && !canSendEmpty)}
          title={"Send"}
          aria-label={"Send"}
          className={cn(
            "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors",
            "bg-[var(--brand)] text-[var(--text-on-brand)] hover:bg-[var(--brand-hover)] active:bg-[var(--brand-active)]",
            "disabled:cursor-not-allowed disabled:bg-[var(--brand)] disabled:opacity-40",
          )}
        >
          <ArrowUp size={16} strokeWidth={2.25} />
        </button>
      </div>
    </div>
  );
}
