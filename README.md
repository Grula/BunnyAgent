# 🐰 BunnyAgent

**A local-first AI agent platform: a Claude Code-style coding and work agent for any model.**

BunnyAgent runs on your machine and works with the model you choose: DeepSeek, OpenAI, Anthropic,
Gemini, OpenRouter, or a local server such as llama.cpp, vLLM or LM Studio. It has a web app and a
terminal UI on one backend, a team of agents that hand work to each other, and the controls you know
from Claude Code: plan mode, hooks and slash commands.

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

BunnyAgent is a modified version of [CrabAgent](https://github.com/xcl1989/CrabAgent) by Xie Congling
(see [NOTICE.md](NOTICE.md)). What changed is in [CHANGELOG.md](CHANGELOG.md).

---

## Highlights

- **Any model.** Over 20 provider types are built in, plus any OpenAI-compatible server. BunnyAgent
  asks local servers for their real context window and compacts the conversation before it overflows.
- **An agent team.** A General assistant, a Software Engineer, an architect, a reviewer and more. Agents
  delegate to helpers, run them in parallel or in a pipeline, and hand a chat over to a better-suited agent.
- **Chat and Work views.** Talk in Chat; in Work, the conversation sits beside the project's files, a
  code editor, documents, a shared browser and a calendar.
- **Plan mode, hooks and slash commands**, described below.
- **Safety nets.** Every edit is snapshotted and can be rolled back (Molt); other projects can be
  attached to a chat as read-only references; tools that change things can require your approval per agent.
- **Extensible.** MCP servers, 40 bundled skills, your own skills, and custom Python tools in
  `<project>/.bunnyagent/tools/`.
- **Goals.** Give a chat a goal and the agent keeps working on it across turns, with checkpoints.

## Plan mode

Switch on **Plan** in the message box (or type `/plan`) and the agent only researches: it reads and
searches files, runs read-only commands and looks things up, and helpers it sends stay in plan mode too.
Edits, other commands, tests and commits are refused before anything runs. When it understands the task,
it shows you a plan:

- **Approve and start**: plan mode turns off and the agent carries the plan out in the same turn.
- **Keep planning**, or your own words: the agent revises the plan.

In the terminal UI, `/plan` switches it; the agent replies with its plan, and `/plan` again lets it proceed.

## Hooks

Your own shell commands at fixed points of a run, in the same format as Claude Code's `hooks` setting.

| Event | When | What it can do |
|---|---|---|
| `PreToolUse` | before a tool runs | block the call, let it run without asking, or always ask |
| `PostToolUse` | after a tool ran | tell the agent something (lint errors after an edit, for example) |
| `UserPromptSubmit` | when you send a message | add context for the agent, or stop the message |
| `Stop` / `SubagentStop` | when an agent is about to finish | send it back to work (at most 3 times per run) |

Each command gets the event as JSON on stdin and runs in the project folder. Exit code 2 blocks, with
stderr as the reason. Edit hooks in **Settings → Hooks**: for all projects (`~/.bunnyagent/hooks.json`)
or for one (`<project>/.bunnyagent/hooks.json`). For example, refuse force pushes and format Python
files after each edit:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "bash",
        "hooks": [{ "type": "command", "command": "jq -r .tool_input.command | grep -q 'push --force' && { echo 'No force pushes' >&2; exit 2; } || true" }]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "edit|write",
        "hooks": [{ "type": "command", "command": "jq -r .tool_input.file_path | grep '\\.py$' | xargs -r ruff format", "timeout": 30 }]
      }
    ]
  }
}
```

Tool names are BunnyAgent's (`edit`, `write`, `bash`, ...). What a hook blocks or reports shows in the
chat as a 🪝 note. `/hooks` in the terminal UI lists the active hooks.

## Slash commands

Type `/` in the message box for a menu of commands (arrow keys, Tab or Enter, Esc):

| Command | What it does |
|---|---|
| `/new`, `/clear` | start a new chat |
| `/compact` | compact the chat's history to free context |
| `/model <name>` | switch the model (a part of the name is enough: `/model flash`) |
| `/agent <name>` | switch the agent |
| `/effort <level>` | set the reasoning effort |
| `/plan [on\|off]` | plan mode |
| `/goal [objective]` | set a goal for the chat |
| `/stop` | stop the running agent |
| `/export` | download the chat as Markdown |
| `/hooks` | open Settings → Hooks |

**Your own commands** use Claude Code's format too: a Markdown file in `~/.bunnyagent/commands/` (all
projects) or `<project>/.bunnyagent/commands/` becomes a command. `review.md` is `/review` and
`git/commit.md` is `/git:commit`. `$ARGUMENTS` is replaced by what you type after the command
(`$1`, `$2`, ... by single words):

```markdown
---
description: Review a file for bugs
argument-hint: <file>
---
Review $ARGUMENTS for correctness bugs. Report each one with its line and a fix.
```

The chat shows `/review src/app.py`; the agent gets the whole prompt. Custom commands work in the
terminal UIs too, where `/commands` lists them.

---

## Quick start

BunnyAgent is installed from source. You need Python 3.12+ and Node.js (to build the web app).

```bash
git clone <this repository> BunnyAgent && cd BunnyAgent
make install                      # builds the web app, then pip install -e '.[dev]'

bunnyagent --serve                # web app at http://localhost:5210
bunnyagent                        # terminal UI
bunnyagent "organize this folder" # one task, then exit
```

Optional extras: `pip install -e '.[browser]'` (browser automation; then `playwright install chromium`)
and `pip install -e '.[memory]'` (semantic memory search). Docker: `docker compose up` serves on port 5210.

Add a provider and its API key in the web app (the model picker) or with `/provider` in the terminal UI.

> **Login and network.** The web app's login is `admin` / `zorya`, and it can't be changed in the
> app yet (see the roadmap). Keep BunnyAgent on your own machine: set `BUNNY_SERVE_HOST=127.0.0.1` so it
> listens only locally, and set your own `BUNNY_JWT_SECRET`, since the built-in default is public.

## Configuration

Settings are environment variables (or a `.env` file). Older `CRAB_*` names still work.

| Variable | Default | Description |
|---|---|---|
| `BUNNY_SERVE_HOST` | `0.0.0.0` | Address the web server listens on |
| `BUNNY_SERVE_PORT` | `5210` | Web server port |
| `BUNNY_JWT_SECRET` | a fixed default | Signing key for logins: **set your own** |
| `BUNNY_DB_URL` | `~/.bunnyagent/bunnyagent.db` | Database (SQLite) |
| `BUNNY_MAX_ITERATIONS` | `200` | Steps an agent may take per run |
| `BUNNY_MAX_TOKENS` | `16384` | Longest reply per model call |
| `BUNNY_WEB_PROXY` | (empty) | HTTP proxy for the web tools |

Your data lives in `~/.bunnyagent/` (database, hooks, commands, skills). A project's own folder is
`<project>/.bunnyagent/` (snapshots, tools, skills, hooks, commands).

## Terminal UI commands

`/help` lists them all. The main ones: `/model`, `/models`, `/provider`, `/agents`, `/agent`,
`/delegate`, `/new`, `/sessions`, `/session`, `/memory`, `/skills`, `/plan`, `/hooks`, `/commands`,
`/export`, `/abort`, `/exit`.

## Development

```bash
PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider -n auto   # Python tests (~1 min)
cd frontend && npx tsc -b && npx vitest run                       # web app: types and tests
make static                                                       # rebuild the web app the server serves
```

[AGENTS.md](AGENTS.md) has the layout, conventions and checks for anyone (or any agent) working on the code.

---

## Roadmap

**Done recently**

- Plan mode, hooks and slash commands (Claude Code parity).
- Messages sent in the moment a reply finishes are no longer lost.
- Leaner tool set: email, scheduled tasks and the Office tools were removed; each agent gets only the
  tools it can use.

**Next**

- **Safer defaults:** generate a random login signing key on first start instead of the fixed default,
  and a first-run "set your password" step with a way to change it later.
- **Background helpers with tools:** send a helper off with its own tools while the main agent keeps
  working; its result arrives as a message when it is done.
- **Plan mode:** a second approve option that also auto-approves the plan's edits.

**Later**

- More evals on unfamiliar real-world repositories and on local models, to keep the agents' prompts honest.

## License

GNU Affero General Public License v3 (AGPLv3) for non-commercial use; commercial use needs a separate
license from the author. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).
