"""Provider protocol, shared context/helpers, and default registry."""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from tmux_auto_rename.compact import meaningful_pane_title
from tmux_auto_rename.config import Config, DEFAULT_PROVIDER_ORDER
from tmux_auto_rename.proc import ProcessInfo, ProcessInspector

_RUNTIME_LAUNCHERS = frozenset({"node", "nodejs", "python", "python3", "bun", "deno", "tsx", "npx"})


class RunCache:
    """Per-invocation cache for expensive resources like read-only SQLite handles."""

    def __init__(self) -> None:
        self._sqlite_conns: dict[str, sqlite3.Connection | None] = {}

    def sqlite_ro(self, db_path: str) -> sqlite3.Connection | None:
        """Open (or return cached) read-only SQLite connection for *db_path*."""
        norm = os.path.abspath(os.path.expanduser(db_path))
        if norm in self._sqlite_conns:
            return self._sqlite_conns[norm]
        if not os.path.isfile(norm):
            self._sqlite_conns[norm] = None
            return None
        try:
            uri = f"{Path(norm).as_uri()}?mode=ro"
            con = sqlite3.connect(uri, uri=True, timeout=0.2)
        except sqlite3.Error:
            con = None
        self._sqlite_conns[norm] = con
        return con

    def close(self) -> None:
        """Close all cached SQLite connections."""
        for con in self._sqlite_conns.values():
            if con is not None:
                try:
                    con.close()
                except sqlite3.Error:
                    pass
        self._sqlite_conns.clear()


@dataclass
class WindowContext:
    """Normalized window + process context passed to title providers."""

    window_id: str
    session_id: str
    session_name: str
    automatic_rename: str
    pane_pid: int
    fg_pid: int
    pane_cmd: str
    pane_path: str
    pane_title: str
    cur_title: str
    cur_pid: str
    fg_info: ProcessInfo
    inspector: ProcessInspector
    config: Config
    hostname: str
    home: str
    cache: RunCache = field(default_factory=RunCache)
    _tree_cache: list[int] | None = field(default=None, repr=False)
    _files_cache: list[str] | None = field(default=None, repr=False)

    @property
    def base_dir(self) -> str:
        """Return '~' when at $HOME or the basename of pane_path."""
        norm_path = self.pane_path.rstrip("/") or "/"
        norm_home = self.home.rstrip("/") if self.home else ""
        if norm_home and norm_path == norm_home:
            return "~"
        return os.path.basename(norm_path) or "/"

    def process_tree(self) -> list[int]:
        """Return foreground PID and its direct/indirect child PIDs."""
        if self._tree_cache is None:
            self._tree_cache = self.inspector.get_process_tree(self.fg_pid)
        return self._tree_cache

    def open_files(self) -> list[str]:
        """Lazily fetch deduplicated open file paths for the foreground process tree."""
        if self._files_cache is None:
            self._files_cache = self.inspector.get_open_files(self.process_tree())
        return self._files_cache

    def sticky_title(self, app_name: str) -> str:
        """Return previously resolved title if the same foreground PID is still active."""
        if self.cur_pid == str(self.fg_pid) and self.cur_title and self.cur_title != app_name:
            return self.cur_title
        return ""

    def app_fallback(self, app_name: str) -> str:
        """Return fallback label combining *app_name* and non-home working directory."""
        return app_name if self.base_dir == "~" else f"{app_name}:{self.base_dir}"

    def osc_fallback(self) -> str:
        """Return meaningful OSC pane title if available."""
        return meaningful_pane_title(self.pane_title, self.hostname)


class Provider(Protocol):
    """Protocol implemented by every title resolution provider."""

    name: str

    def matches(self, ctx: WindowContext) -> bool:
        """Return True if this provider handles the window's active command/process."""

    def resolve(self, ctx: WindowContext) -> str | None:
        """Return raw (uncompacted) window title or None to pass to the next provider."""


def matches_tool_name(
    ctx: WindowContext,
    tool_name: str,
    extra_exe_substrings: tuple[str, ...] = (),
) -> bool:
    """Match a CLI tool across pane command, comm, executable path, and launcher argv."""
    target = tool_name.lower()
    if ctx.pane_cmd.lower() == target:
        return True
    if ctx.fg_info.comm.lower() == target:
        return True
    exe_lower = ctx.fg_info.exe.lower()
    if exe_lower:
        if os.path.basename(exe_lower) == target:
            return True
        if any(sub in exe_lower for sub in extra_exe_substrings):
            return True
    cmdline = ctx.fg_info.cmdline
    if cmdline:
        arg0_base = os.path.basename(cmdline[0]).lower()
        if arg0_base == target:
            return True
        if arg0_base in _RUNTIME_LAUNCHERS:
            for arg in cmdline[1:4]:
                if arg.startswith("-"):
                    continue
                arg_base = os.path.basename(arg).lower()
                if arg_base == target or arg_base.startswith(f"{target}.") or f"/{target}" in arg.lower():
                    return True
                break
    return False


def tail_read_lines(path: str, max_bytes: int = 65536) -> list[str]:
    """Read lines from the tail of a UTF-8 file without loading huge transcripts."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                raw = f.read()
                nl = raw.find(b"\n")
                if nl != -1:
                    raw = raw[nl + 1 :]
            else:
                raw = f.read()
        return raw.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def safe_json_loads(line: str) -> dict | None:
    """Parse a JSON object line, returning None on malformed lines or non-dict payloads."""
    if not line or not line.lstrip().startswith("{"):
        return None
    try:
        obj = json.loads(line)
    except (ValueError, TypeError):
        return None
    return obj if isinstance(obj, dict) else None


def find_git_root_and_branch(path: str) -> tuple[str | None, str | None]:
    """Walk upward from *path* to find Git repository root and branch without spawning git."""
    if not path:
        return None, None
    cur = os.path.abspath(path)
    while True:
        dot_git = os.path.join(cur, ".git")
        git_dir: str | None = None
        if os.path.isdir(dot_git):
            git_dir = dot_git
        elif os.path.isfile(dot_git):
            try:
                with open(dot_git, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read().strip()
                if content.startswith("gitdir:"):
                    raw_dir = content.split(":", 1)[1].strip()
                    git_dir = raw_dir if os.path.isabs(raw_dir) else os.path.normpath(os.path.join(cur, raw_dir))
            except OSError:
                git_dir = None
        if git_dir:
            branch = _read_git_head_branch(git_dir)
            return cur, branch
        parent = os.path.dirname(cur)
        if parent == cur:
            return None, None
        cur = parent


def _read_git_head_branch(git_dir: str) -> str | None:
    head_path = os.path.join(git_dir, "HEAD")
    try:
        with open(head_path, "r", encoding="utf-8", errors="replace") as f:
            head = f.read().strip()
    except OSError:
        return None
    if head.startswith("ref:"):
        ref = head.split(":", 1)[1].strip()
        prefix = "refs/heads/"
        return ref[len(prefix) :] if ref.startswith(prefix) else os.path.basename(ref)
    return head[:7] if head else None


def build_providers(enabled_names: list[str] | None = None) -> list[Provider]:
    """Instantiate configured providers in resolution priority order."""
    from tmux_auto_rename.providers.agy import AntigravityProvider
    from tmux_auto_rename.providers.claude import ClaudeCodeProvider
    from tmux_auto_rename.providers.codex import CodexProvider
    from tmux_auto_rename.providers.gemini import GeminiCliProvider
    from tmux_auto_rename.providers.generic import GenericProgramProvider
    from tmux_auto_rename.providers.opencode import OpenCodeProvider
    from tmux_auto_rename.providers.shell import ShellProvider
    from tmux_auto_rename.providers.ssh import SshProvider

    registry: dict[str, Provider] = {
        "agy": AntigravityProvider(),
        "claude": ClaudeCodeProvider(),
        "codex": CodexProvider(),
        "opencode": OpenCodeProvider(),
        "gemini": GeminiCliProvider(),
        "ssh": SshProvider(),
        "shell": ShellProvider(),
        "generic": GenericProgramProvider(),
    }
    order = enabled_names if enabled_names else list(DEFAULT_PROVIDER_ORDER)
    providers: list[Provider] = []
    seen: set[str] = set()
    for name in order:
        key = name.strip().lower()
        if key in registry and key not in seen:
            providers.append(registry[key])
            seen.add(key)
    return providers
