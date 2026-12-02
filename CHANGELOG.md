# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-02

### Added
- Zero-dependency, zero-LLM automatic `tmux` window naming engine (`src/tmux_auto_rename`).
- Native TPM plugin loader (`auto-rename.tmux`) and standalone installer (`install.sh`).
- Built-in read-only providers for:
  - Google Antigravity CLI (`agy`) via `/proc/fd` lock/DB correlation + `conversation_summaries.db`
  - Claude Code (`claude`, `node`, and versioned binaries) via open FDs, PID session files, encoded project `.jsonl` tail-reads (`custom-title` > `ai-title` > `summary`), and spinner-stripped OSC titles
  - OpenAI Codex CLI (`codex`) via rollout FDs, `session_index.jsonl`, and `state_*.sqlite`
  - OpenCode (`opencode`) via `opencode.db` (`session_v2` / `session`)
  - Gemini CLI (`gemini`) via OSC title and local chat JSON metadata
  - OpenSSH (`ssh`) via full option flag parsing (`ssh:<host>`)
  - Shells (`bash`, `zsh`, `sh`, `fish`, `dash`, `nu`, `pwsh`, `tcsh`, `ksh`) with optional lock-free Git root/branch resolution
  - Generic program fallback via cleaned OSC `pane_title` or `cmd:dir`
- East-Asian-Width display-column compactor with English stopword trimming, spinner/decoration stripping, and tmux format delimiter sanitization.
- Cross-platform process inspection (`linux-proc` fast path and `posix-ps-lsof` fallback for macOS/BSD).
- CLI utilities: `--once`, `--status-hook` (debounced background sync), `--dry-run`, `--json`, `--doctor`, `--rename-sessions`, `--max-cols`, `--socket`, and `--version`.
- Opt-in numeric tmux session auto-renaming (`@auto_rename_sessions`).
- Full unit + headless `tmux` integration test suite and GitHub Actions CI matrix (Linux + macOS).
