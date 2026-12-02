# tmux-auto-rename

<div align="center">

[![CI](https://github.com/yazzang-homelab/tmux-auto-rename/actions/workflows/ci.yml/badge.svg)](https://github.com/yazzang-homelab/tmux-auto-rename/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](pyproject.toml)
[![tmux 3.2+](https://img.shields.io/badge/tmux-3.2%2B-1BB91F.svg)](#installation)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-success.svg)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey.svg)](#how-it-works)

**English** | [한국어](README.ko.md)

**Zero-LLM, zero-token, sub-15ms automatic `tmux` window naming.**  
Pulls live AI conversation titles directly from local coding agent metadata (Claude Code, Codex, OpenCode, Gemini CLI, Antigravity `agy`), SSH hosts, and Git repositories / folders.

</div>

---

## Why `tmux-auto-rename`?

When you run multiple coding agents, SSH sessions, and shells side by side, `tmux` collapses your status bar into useless labels:

```text
# Before (tmux default)
[0] 1:zsh*  2:node  3:2.1.334  4:ssh  5:python3  6:zsh

# After (tmux-auto-rename)
[0] 1:api-server*  2:Fix JWT auth  3:Refactor DB pool  4:ssh:prod-1  5:OpenCode API  6:~
```

Instead of scraping pane text and paying an LLM every 20 seconds to re-summarize what is already on disk, `tmux-auto-rename` inspects the foreground process tree and reads the local session metadata that your AI coding tools **already write** — in read-only mode, with **zero API cost** and **sub-15ms latency**.

---

## Comparison

| Approach | AI Task Titles | Extra LLM Cost | Latency | Manual Rename Safe | CJK Width Aware |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **tmux built-in** (`automatic-rename`) | No (`node`, `zsh`, version string) | None | Instant | Yes | No |
| **Folder/command plugins** (`tmux-window-name`, `tmux-autoname`) | Project/branch only | None | Fast | Yes | Partial |
| **LLM-polling daemons** (`tmux-ai-titles`) | Yes (via `capture-pane` + LLM) | Paid / rate-limited | Seconds | Varies | No |
| **`tmux-auto-rename`** | **Yes (local agent metadata)** | **Zero ($0)** | **~5–15 ms** | **Yes (`@auto_title`)** | **Yes (East Asian Width)** |

---

## How It Works

```mermaid
flowchart LR
    H["tmux hooks & debounced status-right"] --> P["Foreground Process & FD Tracer<br/>(Linux /proc fast path · macOS ps/lsof)"]
    P --> C["Provider Chain<br/>agy -> claude -> codex -> opencode -> gemini -> ssh -> shell -> generic"]
    C --> W["CJK Width Compactor<br/>Stopwords · Spinner Strip · Sanitizer"]
    W --> T["Single-Batch tmux Update<br/>set @auto_title + automatic-rename"]
```

1. **Non-blocking triggers**: Lightweight tmux hooks (`after-new-window`, `pane-focus-in`, `after-select-window`, `client-session-changed`) plus a debounced `--status-hook` keep tabs fresh without blocking your status bar.
2. **Process & FD correlation**: Finds each pane's foreground process group (`tpgid`), walks its short process tree, and matches open file descriptors (`/proc/<pid>/fd` on Linux, `lsof` fallback on macOS/BSD) to pinpoint the exact conversation file or lock.
3. **Read-only metadata extraction**: Queries local SQLite databases (`?mode=ro`) or tail-reads append-only `.jsonl` transcripts—never executing extra LLM calls.
4. **Terminal-safe compaction**: Strips ANSI/tmux format delimiters (`#`, `[`, `]`) and agent Braille spinners (`✳`, `⠐`, `⠋`), drops English stopwords when over budget, and fits wide CJK characters accurately using Unicode East Asian Width.
5. **Non-destructive tmux integration**: Writes to `@auto_title` rather than calling `rename-window`, so manual renames automatically disable `automatic-rename` and stay untouched forever (until you press `Prefix + R` to re-enable).

---

## Supported Agents & Sources

| Provider | Detection | Local Metadata Sources (Read-Only) | Zero-Token Guarantee |
| :--- | :--- | :--- | :---: |
| **Antigravity (`agy`)** | `agy` process / binary | Open `/presence/<uuid>.lock` & `/conversations/<uuid>.db` FDs → `~/.gemini/antigravity-cli/conversation_summaries.db` | Yes |
| **Claude Code (`claude`)** | `claude`, `node .../claude`, or versioned binary path containing `/claude/` (e.g. `2.1.334`) | Open `.jsonl` / `session-env` FD → `~/.claude/sessions/<pid>.json` → encoded project `.jsonl` tail-read (`custom-title` > `ai-title` > `summary`) → spinner-stripped OSC title | Yes |
| **OpenAI Codex (`codex`)** | `codex` process / binary | Open `rollout-*-<uuid>.jsonl` FD → `~/.codex/session_index.jsonl` → `~/.codex/state_*.sqlite` (`threads.title`) | Yes |
| **OpenCode (`opencode`)** | `opencode` process / binary | `$OPENCODE_DATA/opencode.db` or `~/.local/share/opencode/opencode.db` (`session_v2` / `session`) | Yes |
| **Gemini CLI (`gemini`)** | `gemini` process / binary | OSC pane title → open chat JSON FD or `~/.gemini/tmp/*/chats/*.json` | Yes |
| **OpenSSH (`ssh`)** | `ssh` cmdline | Parses OpenSSH flags (`-p`, `-i`, `-o`, `--`, `user@host`, `ssh://`) → `ssh:<host>` | Yes |
| **Shells** | `bash`, `zsh`, `sh`, `fish`, `dash`, `nu`, `pwsh`, `tcsh`, `ksh` | `~` or directory basename; optional Git repo root & branch (`@auto_rename_git_root`) | Yes |
| **Generic Fallback** | Any other foreground program | Cleaned OSC `pane_title` (filtering `hostname`, `localhost`, `user@host:`) or `cmd:dir` | Yes |

---

## Installation

### Requirements

- **tmux** 3.2+ (tested on 3.5a)
- **Python** 3.9+ (standard library only — zero `pip` runtime dependencies)
- **OS**: Linux (`/proc`) or macOS / BSD (`ps` + `lsof`)

### Option 1: TPM (Tmux Plugin Manager) — Recommended

Add to `~/.tmux.conf`:

```tmux
set -g @plugin 'yazzang-homelab/tmux-auto-rename'
```

Reload tmux and press `prefix + I` to install.

### Option 2: Standalone Installer (No TPM)

```bash
curl -fsSL https://raw.githubusercontent.com/yazzang-homelab/tmux-auto-rename/main/install.sh | bash -s -- --configure
tmux source-file ~/.tmux.conf
```

Or from a local clone:

```bash
git clone https://github.com/yazzang-homelab/tmux-auto-rename.git
cd tmux-auto-rename
./install.sh --configure
tmux source-file ~/.tmux.conf
```

### Option 3: `pipx` / `uv` / `pip` (CLI + Manual Hook)

```bash
pipx install git+https://github.com/yazzang-homelab/tmux-auto-rename.git
# or
uv tool install git+https://github.com/yazzang-homelab/tmux-auto-rename.git
```

Then verify your setup:

```bash
tmux-auto-rename --doctor
```

---

## Diagnostics & Dry Run

Preview what every window will be named without touching tmux:

```bash
tmux-auto-rename --dry-run
```

Example output:

```text
WINDOW  AUTO  CMD      PROVIDER  RAW TITLE                         COMPACT TITLE       ACTION
------  ----  -------  --------  --------------------------------  ------------------  ---------
@1      on    2.1.334  claude    Refactor OAuth token refresh      Refactor OAuth…     update
@2      on    codex    codex     Add retry backoff to worker       Add retry backoff   update
@3      on    ssh      ssh       ssh:prod-gateway-01               ssh:prod-gateway…   unchanged
@4      off   zsh      manual    -                                 deploy-notes        skip (manual)
```

Machine-readable JSON output:

```bash
tmux-auto-rename --json
```

Environment & agent-store diagnostics:

```bash
tmux-auto-rename --doctor
```

---

## Configuration

Configure any option in `~/.tmux.conf` **above** TPM's `run '~/.tmux/plugins/tpm/tpm'` (or above `run-shell ".../auto-rename.tmux"`):

| tmux Option | Default | Description |
| :--- | :--- | :--- |
| `@auto_rename_max_cols` | `18` | Maximum display columns per window title (minimum `6`; CJK chars count as 2 columns). |
| `@auto_rename_interval` | `3.0` | Minimum seconds between background `--status-hook` refreshes. |
| `@auto_rename_status_refresh` | `on` | Set to `off` if you only want event-driven hooks without touching `status-right`. |
| `@auto_rename_reset_key` | `R` | Key (`prefix + <key>`) bound to re-enable auto-rename on a manually renamed window (`off` to disable). |
| `@auto_rename_git_root` | `off` | Set to `on` so shell panes show the Git repository root name instead of the subdirectory name. |
| `@auto_rename_git_branch` | `off` | When `on` alongside `@auto_rename_git_root`, displays `repo:branch` for non-`main`/`master` branches. |
| `@auto_rename_sessions` | `off` | Opt-in: renames purely numeric tmux session names (`0`, `1`, ...) from the active workspace/Git root. |
| `@auto_rename_cwd_fallback` | `on` | Allow Claude/Codex/Gemini providers to look up the latest session matching pane CWD when no open FD matches. |
| `@auto_rename_providers` | `agy,claude,codex,opencode,gemini,ssh,shell,generic` | Comma-separated ordered list of active providers. |
| `@auto_rename_agy_db` | `~/.gemini/antigravity-cli/conversation_summaries.db` | Custom path to Antigravity SQLite DB. |
| `@auto_rename_claude_dir` | `~/.claude` | Custom Claude Code state directory. |
| `@auto_rename_codex_dir` | `~/.codex` | Custom Codex CLI state directory. |
| `@auto_rename_opencode_db` | `~/.local/share/opencode/opencode.db` | Custom OpenCode SQLite DB path (respects `$OPENCODE_DATA` & `$XDG_DATA_HOME`). |
| `@auto_rename_gemini_dir` | `~/.gemini` | Custom Gemini CLI state directory. |

Example `~/.tmux.conf`:

```tmux
set -g @auto_rename_max_cols 20
set -g @auto_rename_git_root on
set -g @auto_rename_git_branch on
set -g @auto_rename_sessions on

set -g @plugin 'yazzang-homelab/tmux-auto-rename'
```

---

## Manual Rename Protection

Because `tmux-auto-rename` updates `@auto_title` inside `automatic-rename-format` instead of calling `tmux rename-window`:

- Whenever you manually rename a window (`prefix + ,` or `tmux rename-window my-task`), tmux automatically flips `automatic-rename` to `off` for that window.
- `tmux-auto-rename` respects `automatic-rename == off` and **never overwrites your custom window name**.
- Want automatic naming back on that window later? Press **`prefix + R`** (configurable via `@auto_rename_reset_key`).

---

## Writing a Custom Provider

Providers implement a simple 2-method protocol in [`src/tmux_auto_rename/providers/__init__.py`](src/tmux_auto_rename/providers/__init__.py):

```python
from tmux_auto_rename.providers import WindowContext

class DockerComposeProvider:
    name = "compose"

    def matches(self, ctx: WindowContext) -> bool:
        return ctx.pane_cmd == "docker" and "compose" in ctx.fg_info.cmdline

    def resolve(self, ctx: WindowContext) -> str | None:
        return f"dc:{ctx.base_dir}"
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, test guidelines, and PR checklists.

---

## Privacy & Security

- **Zero network requests**: Never contacts any external API or model endpoint.
- **Read-only database access**: All SQLite databases are opened strictly with `?mode=ro` URI mode and a short lock timeout (`0.2s`), so your coding agents are never blocked or modified.
- **Local-only operation**: All window metadata stays inside your local `tmux` server.

---

## License

[MIT](LICENSE) © 2026 Lee SaYah
