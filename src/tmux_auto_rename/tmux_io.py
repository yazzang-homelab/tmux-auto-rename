"""Safe subprocess wrappers for interacting with tmux."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

WINDOW_FORMAT = (
    "#{window_id}\t#{session_id}\t#{session_name}\t#{automatic-rename}\t"
    "#{pane_pid}\t#{pane_current_command}\t#{pane_current_path}\t"
    "#{pane_title}\t#{@auto_title}\t#{@auto_pid}"
)
SESSION_FORMAT = "#{session_id}\t#{session_name}"


@dataclass(frozen=True)
class TmuxWindow:
    """Raw snapshot of a tmux window and its active pane."""

    window_id: str
    session_id: str
    session_name: str
    automatic_rename: str
    pane_pid: int
    pane_cmd: str
    pane_path: str
    pane_title: str
    cur_title: str
    cur_pid: str


@dataclass(frozen=True)
class TmuxSession:
    """Raw snapshot of a tmux session."""

    session_id: str
    session_name: str


class TmuxClient:
    """Thin wrapper around the `tmux` binary supporting isolated `-L <socket>` testing."""

    def __init__(self, socket_name: str | None = None, tmux_bin: str | None = None) -> None:
        self.socket_name = socket_name
        self.tmux_bin = tmux_bin or shutil.which("tmux") or "tmux"

    def _base_cmd(self) -> list[str]:
        cmd = [self.tmux_bin]
        if self.socket_name:
            cmd.extend(["-L", self.socket_name])
        return cmd

    def run(self, args: list[str], timeout: float = 2.0) -> subprocess.CompletedProcess[str]:
        """Run a tmux command and return the CompletedProcess without raising on non-zero exit."""
        return subprocess.run(
            self._base_cmd() + args,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )

    def version(self) -> str:
        """Return `tmux -V` output or empty string if unavailable."""
        try:
            res = subprocess.run(
                [self.tmux_bin, "-V"],
                text=True,
                capture_output=True,
                timeout=1.5,
                check=False,
            )
            return res.stdout.strip() if res.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def get_global_options(self) -> dict[str, str]:
        """Read global tmux user/server options into a dict."""
        try:
            res = self.run(["show-options", "-g"])
        except (OSError, subprocess.SubprocessError):
            return {}
        if res.returncode != 0:
            return {}
        options: dict[str, str] = {}
        for line in res.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split(None, 1)
            key = parts[0]
            val = parts[1].strip() if len(parts) > 1 else ""
            if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                val = val[1:-1]
            options[key] = val
        return options

    def list_windows(self) -> list[TmuxWindow]:
        """List all windows across all sessions in the tmux server."""
        try:
            res = self.run(["list-windows", "-a", "-F", WINDOW_FORMAT])
        except (OSError, subprocess.SubprocessError):
            return []
        if res.returncode != 0:
            return []
        windows: list[TmuxWindow] = []
        for line in res.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) != 10:
                continue
            try:
                pane_pid = int(parts[4])
            except ValueError:
                continue
            windows.append(
                TmuxWindow(
                    window_id=parts[0],
                    session_id=parts[1],
                    session_name=parts[2],
                    automatic_rename=parts[3],
                    pane_pid=pane_pid,
                    pane_cmd=parts[5],
                    pane_path=parts[6],
                    pane_title=parts[7],
                    cur_title=parts[8],
                    cur_pid=parts[9],
                )
            )
        return windows

    def list_sessions(self) -> list[TmuxSession]:
        """List all sessions in the tmux server."""
        try:
            res = self.run(["list-sessions", "-F", SESSION_FORMAT])
        except (OSError, subprocess.SubprocessError):
            return []
        if res.returncode != 0:
            return []
        sessions: list[TmuxSession] = []
        for line in res.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) != 2:
                continue
            sessions.append(TmuxSession(session_id=parts[0], session_name=parts[1]))
        return sessions

    def apply_window_updates(self, updates: list[tuple[str, str, str]]) -> bool:
        """Apply `(@auto_title, @auto_pid, automatic-rename on)` for all windows in one tmux command."""
        if not updates:
            return True
        args: list[str] = []
        for wid, title, pid_s in updates:
            if args:
                args.append(";")
            args.extend(
                [
                    "set-option",
                    "-wq",
                    "-t",
                    wid,
                    "@auto_title",
                    title,
                    ";",
                    "set-option",
                    "-wq",
                    "-t",
                    wid,
                    "@auto_pid",
                    pid_s,
                    ";",
                    "set-option",
                    "-wq",
                    "-t",
                    wid,
                    "automatic-rename",
                    "on",
                ]
            )
        try:
            res = self.run(args)
            return res.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def apply_session_renames(self, renames: list[tuple[str, str]]) -> bool:
        """Apply session renames `(session_id, new_name)` in a single batched tmux command."""
        if not renames:
            return True
        args: list[str] = []
        for sid, new_name in renames:
            if args:
                args.append(";")
            args.extend(["rename-session", "-t", sid, new_name])
        try:
            res = self.run(args)
            return res.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
