"""Core window and session renaming decision engine."""

from __future__ import annotations

import os
import re
import socket
from dataclasses import dataclass

from tmux_auto_rename.compact import compact_title, sanitize
from tmux_auto_rename.config import Config
from tmux_auto_rename.proc import ProcessInspector
from tmux_auto_rename.providers import (
    Provider,
    RunCache,
    WindowContext,
    build_providers,
    find_git_root_and_branch,
)
from tmux_auto_rename.tmux_io import TmuxClient, TmuxSession, TmuxWindow

_NUMERIC_SESSION_RE = re.compile(r"^\d+$")
_SESSION_BAD_CHARS_RE = re.compile(r"[:.\s/]+")


@dataclass(frozen=True)
class WindowDecision:
    """Computed naming decision for a single tmux window."""

    window_id: str
    session_id: str
    session_name: str
    automatic_rename: str
    pane_cmd: str
    fg_pid: int
    provider: str
    raw_title: str
    compact_title: str
    cur_title: str
    cur_pid: str
    skipped_manual: bool
    needs_update: bool

    def to_dict(self) -> dict[str, object]:
        """Serialize decision for JSON CLI output."""
        return {
            "window_id": self.window_id,
            "session_id": self.session_id,
            "session_name": self.session_name,
            "automatic_rename": self.automatic_rename == "1",
            "pane_cmd": self.pane_cmd,
            "fg_pid": self.fg_pid,
            "provider": self.provider,
            "raw_title": self.raw_title,
            "compact_title": self.compact_title,
            "cur_title": self.cur_title,
            "cur_pid": self.cur_pid,
            "skipped_manual": self.skipped_manual,
            "needs_update": self.needs_update,
        }


def compute_updates(
    windows: list[TmuxWindow],
    config: Config,
    inspector: ProcessInspector | None = None,
    providers: list[Provider] | None = None,
    hostname: str | None = None,
    home: str | None = None,
) -> list[WindowDecision]:
    """Evaluate all tmux windows and compute pending `@auto_title` updates."""
    proc = inspector or ProcessInspector()
    active_providers = providers if providers is not None else build_providers(config.enabled_providers)
    host = socket.gethostname() if hostname is None else hostname
    user_home = os.path.expanduser("~") if home is None else home
    cache = RunCache()
    decisions: list[WindowDecision] = []

    try:
        for win in windows:
            if win.automatic_rename != "1":
                decisions.append(
                    WindowDecision(
                        window_id=win.window_id,
                        session_id=win.session_id,
                        session_name=win.session_name,
                        automatic_rename=win.automatic_rename,
                        pane_cmd=win.pane_cmd,
                        fg_pid=win.pane_pid,
                        provider="manual",
                        raw_title="",
                        compact_title=win.cur_title,
                        cur_title=win.cur_title,
                        cur_pid=win.cur_pid,
                        skipped_manual=True,
                        needs_update=False,
                    )
                )
                continue

            fg_pid = proc.get_tpgid(win.pane_pid)
            fg_info = proc.get_process_info(fg_pid)
            ctx = WindowContext(
                window_id=win.window_id,
                session_id=win.session_id,
                session_name=win.session_name,
                automatic_rename=win.automatic_rename,
                pane_pid=win.pane_pid,
                fg_pid=fg_pid,
                pane_cmd=win.pane_cmd,
                pane_path=win.pane_path,
                pane_title=win.pane_title,
                cur_title=win.cur_title,
                cur_pid=win.cur_pid,
                fg_info=fg_info,
                inspector=proc,
                config=config,
                hostname=host,
                home=user_home,
                cache=cache,
            )

            chosen_provider = "fallback"
            raw_title = ""
            for provider in active_providers:
                if not provider.matches(ctx):
                    continue
                resolved = provider.resolve(ctx)
                if resolved:
                    chosen_provider = provider.name
                    raw_title = resolved
                    break

            compacted = compact_title(raw_title, max_cols=config.max_cols)
            if not compacted:
                compacted = compact_title(win.pane_cmd or "~", max_cols=config.max_cols)

            fg_pid_s = str(fg_pid)
            needs_update = compacted != win.cur_title or fg_pid_s != win.cur_pid
            decisions.append(
                WindowDecision(
                    window_id=win.window_id,
                    session_id=win.session_id,
                    session_name=win.session_name,
                    automatic_rename=win.automatic_rename,
                    pane_cmd=win.pane_cmd,
                    fg_pid=fg_pid,
                    provider=chosen_provider,
                    raw_title=raw_title,
                    compact_title=compacted,
                    cur_title=win.cur_title,
                    cur_pid=win.cur_pid,
                    skipped_manual=False,
                    needs_update=needs_update,
                )
            )
    finally:
        cache.close()

    return decisions


def compute_session_renames(
    windows: list[TmuxWindow],
    sessions: list[TmuxSession],
    config: Config,
    home: str | None = None,
) -> list[tuple[str, str]]:
    """Compute opt-in renames for purely numeric tmux session names (e.g. `0`, `1`)."""
    if not config.rename_sessions or not sessions:
        return []

    user_home = (os.path.expanduser("~") if home is None else home).rstrip("/")
    first_window_by_session: dict[str, TmuxWindow] = {}
    for win in windows:
        first_window_by_session.setdefault(win.session_id, win)

    used_names = {s.session_name for s in sessions}
    renames: list[tuple[str, str]] = []

    for sess in sessions:
        if not _NUMERIC_SESSION_RE.match(sess.session_name):
            continue
        win = first_window_by_session.get(sess.session_id)
        if win is None:
            continue

        base_name = _derive_session_name(win.pane_path, user_home)
        if not base_name:
            continue

        candidate = base_name
        suffix = 2
        while candidate in used_names:
            candidate = f"{base_name}-{suffix}"
            suffix += 1
        used_names.discard(sess.session_name)
        used_names.add(candidate)
        renames.append((sess.session_id, candidate))

    return renames


def _derive_session_name(pane_path: str, home: str) -> str:
    norm_path = pane_path.rstrip("/") if pane_path else ""
    if not norm_path:
        return "main"
    if home and norm_path == home:
        raw = "home"
    else:
        root, _ = find_git_root_and_branch(norm_path)
        target_dir = root.rstrip("/") if root else norm_path
        raw = os.path.basename(target_dir) or "root"

    cleaned = _SESSION_BAD_CHARS_RE.sub("-", sanitize(raw)).strip("-")
    return cleaned or "main"


def sync_once(
    tmux: TmuxClient | None = None,
    config: Config | None = None,
    inspector: ProcessInspector | None = None,
    apply: bool = True,
    rename_sessions_override: bool | None = None,
) -> tuple[list[WindowDecision], list[tuple[str, str]]]:
    """Run one full inspection and optional batched tmux update cycle."""
    client = tmux or TmuxClient()
    cfg = config or Config.from_sources(client.get_global_options())
    if rename_sessions_override is not None:
        cfg.rename_sessions = rename_sessions_override

    windows = client.list_windows()
    decisions = compute_updates(windows, cfg, inspector=inspector)
    session_renames: list[tuple[str, str]] = []
    if cfg.rename_sessions:
        sessions = client.list_sessions()
        session_renames = compute_session_renames(windows, sessions, cfg)

    if apply:
        updates = [
            (d.window_id, d.compact_title, str(d.fg_pid))
            for d in decisions
            if d.needs_update and not d.skipped_manual
        ]
        if updates:
            client.apply_window_updates(updates)
        if session_renames:
            client.apply_session_renames(session_renames)

    return decisions, session_renames
