"""Configuration loading from tmux global options, environment variables, and defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

DEFAULT_PROVIDER_ORDER: tuple[str, ...] = (
    "agy",
    "claude",
    "codex",
    "opencode",
    "gemini",
    "ssh",
    "shell",
    "generic",
)

_TRUE_VALUES = frozenset({"1", "true", "on", "yes"})
_FALSE_VALUES = frozenset({"0", "false", "off", "no"})


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    norm = value.strip().lower()
    if norm in _TRUE_VALUES:
        return True
    if norm in _FALSE_VALUES:
        return False
    return default


def _parse_int(value: str | None, default: int, minimum: int = 1) -> int:
    if value is None:
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


def _parse_float(value: str | None, default: float, minimum: float = 0.2) -> float:
    if value is None:
        return default
    try:
        parsed = float(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


def default_opencode_db_path(env: Mapping[str, str] | None = None) -> str:
    """Resolve the OpenCode SQLite database path following XDG conventions."""
    environ = os.environ if env is None else env
    opencode_data = environ.get("OPENCODE_DATA", "").strip()
    if opencode_data:
        return os.path.expanduser(os.path.join(opencode_data, "opencode.db"))
    xdg_data = environ.get("XDG_DATA_HOME", "").strip()
    if xdg_data:
        return os.path.expanduser(os.path.join(xdg_data, "opencode", "opencode.db"))
    return os.path.expanduser("~/.local/share/opencode/opencode.db")


@dataclass
class Config:
    """Runtime configuration for tmux-auto-rename."""

    max_cols: int = 18
    interval: float = 3.0
    git_root: bool = False
    git_branch: bool = False
    rename_sessions: bool = False
    cwd_fallback: bool = True
    enabled_providers: list[str] | None = None
    agy_db_path: str = "~/.gemini/antigravity-cli/conversation_summaries.db"
    claude_dir: str = "~/.claude"
    codex_dir: str = "~/.codex"
    opencode_db_path: str = ""
    gemini_dir: str = "~/.gemini"

    def __post_init__(self) -> None:
        self.max_cols = max(6, int(self.max_cols))
        self.interval = max(0.2, float(self.interval))
        self.agy_db_path = os.path.expanduser(self.agy_db_path)
        self.claude_dir = os.path.expanduser(self.claude_dir)
        self.codex_dir = os.path.expanduser(self.codex_dir)
        self.gemini_dir = os.path.expanduser(self.gemini_dir)
        if self.opencode_db_path:
            self.opencode_db_path = os.path.expanduser(self.opencode_db_path)
        else:
            self.opencode_db_path = default_opencode_db_path()

    @classmethod
    def from_sources(
        cls,
        tmux_options: Mapping[str, str] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Config:
        """Build Config from tmux `@auto_rename_*` options with env var fallbacks."""
        opts = tmux_options or {}
        environ = os.environ if env is None else env

        def pick(opt_key: str, env_key: str) -> str | None:
            val = opts.get(opt_key)
            if val is not None and val != "":
                return val
            ev = environ.get(env_key)
            if ev is not None and ev != "":
                return ev
            return None

        providers_raw = pick("@auto_rename_providers", "TMUX_AUTO_RENAME_PROVIDERS")
        enabled_providers: list[str] | None = None
        if providers_raw is not None:
            items = [p.strip().lower() for p in providers_raw.split(",") if p.strip()]
            if items:
                enabled_providers = items

        return cls(
            max_cols=_parse_int(pick("@auto_rename_max_cols", "TMUX_AUTO_RENAME_MAX_COLS"), 18, minimum=6),
            interval=_parse_float(pick("@auto_rename_interval", "TMUX_AUTO_RENAME_INTERVAL"), 3.0, minimum=0.2),
            git_root=_parse_bool(pick("@auto_rename_git_root", "TMUX_AUTO_RENAME_GIT_ROOT"), False),
            git_branch=_parse_bool(pick("@auto_rename_git_branch", "TMUX_AUTO_RENAME_GIT_BRANCH"), False),
            rename_sessions=_parse_bool(
                pick("@auto_rename_sessions", "TMUX_AUTO_RENAME_SESSIONS"), False
            ),
            cwd_fallback=_parse_bool(pick("@auto_rename_cwd_fallback", "TMUX_AUTO_RENAME_CWD_FALLBACK"), True),
            enabled_providers=enabled_providers,
            agy_db_path=pick("@auto_rename_agy_db", "TMUX_AUTO_RENAME_AGY_DB")
            or "~/.gemini/antigravity-cli/conversation_summaries.db",
            claude_dir=pick("@auto_rename_claude_dir", "TMUX_AUTO_RENAME_CLAUDE_DIR") or "~/.claude",
            codex_dir=pick("@auto_rename_codex_dir", "TMUX_AUTO_RENAME_CODEX_DIR") or "~/.codex",
            opencode_db_path=pick("@auto_rename_opencode_db", "TMUX_AUTO_RENAME_OPENCODE_DB")
            or default_opencode_db_path(environ),
            gemini_dir=pick("@auto_rename_gemini_dir", "TMUX_AUTO_RENAME_GEMINI_DIR") or "~/.gemini",
        )
