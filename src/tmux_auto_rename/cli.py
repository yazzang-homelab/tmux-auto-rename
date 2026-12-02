"""Command-line interface for tmux-auto-rename."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

from tmux_auto_rename import __version__
from tmux_auto_rename.config import Config
from tmux_auto_rename.engine import WindowDecision, sync_once
from tmux_auto_rename.proc import ProcessInspector
from tmux_auto_rename.tmux_io import TmuxClient


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="tmux-auto-rename",
        description="Zero-LLM, zero-token automatic tmux window naming.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--once",
        action="store_true",
        help="Run a single sync cycle and exit (default).",
    )
    mode.add_argument(
        "--status-hook",
        action="store_true",
        help="Debounced non-blocking hook intended for tmux status-right.",
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect windows and print planned titles without modifying tmux.",
    )
    mode.add_argument(
        "--json",
        action="store_true",
        help="Print dry-run decisions as machine-readable JSON.",
    )
    mode.add_argument(
        "--doctor",
        action="store_true",
        help="Print environment, local agent store, and tmux configuration diagnostics.",
    )
    parser.add_argument(
        "--rename-sessions",
        action="store_true",
        help="Also rename purely numeric tmux sessions (e.g. 0, 1) from active workspace.",
    )
    parser.add_argument(
        "--max-cols",
        type=int,
        default=None,
        help="Override maximum display columns per window title.",
    )
    parser.add_argument(
        "--socket",
        type=str,
        default=None,
        help="Target a specific tmux server socket (`tmux -L <socket>`).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _debounce_file(socket_name: str | None) -> str:
    state_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if not state_dir or not os.path.isdir(state_dir) or not os.access(state_dir, os.W_OK):
        state_dir = "/tmp"
    uid = os.getuid() if hasattr(os, "getuid") else 0
    suffix = f"-{socket_name}" if socket_name else ""
    return os.path.join(state_dir, f"tmux-auto-rename-{uid}{suffix}.ts")


def _handle_status_hook(client: TmuxClient, config: Config, socket_name: str | None, rename_sessions: bool) -> int:
    stamp_path = _debounce_file(socket_name)
    now = time.monotonic()
    last = -1.0
    try:
        with open(stamp_path, "r", encoding="utf-8") as f:
            last = float(f.read().strip())
    except (OSError, ValueError):
        last = -1.0

    # Handle reboot or monotonic reset gracefully
    if last > now:
        last = -1.0

    if last >= 0 and (now - last) < config.interval:
        return 0

    try:
        with open(stamp_path, "w", encoding="utf-8") as f:
            f.write(f"{now:.3f}\n")
    except OSError:
        pass

    cmd = _build_once_command(socket_name=socket_name, rename_sessions=rename_sessions)
    try:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        sync_once(tmux=client, config=config, apply=True, rename_sessions_override=rename_sessions or None)
    return 0


def _build_once_command(socket_name: str | None, rename_sessions: bool) -> list[str]:
    script = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    if script and os.path.isfile(script) and os.access(script, os.X_OK):
        cmd = [script, "--once"]
    else:
        cmd = [sys.executable, "-m", "tmux_auto_rename", "--once"]
    if socket_name:
        cmd.extend(["--socket", socket_name])
    if rename_sessions:
        cmd.append("--rename-sessions")
    return cmd


def _format_dry_run_table(
    decisions: list[WindowDecision],
    session_renames: list[tuple[str, str]],
) -> str:
    if not decisions:
        return "No active tmux windows found."

    headers = ("WINDOW", "AUTO", "CMD", "PROVIDER", "RAW TITLE", "COMPACT TITLE", "ACTION")
    rows: list[tuple[str, ...]] = []
    for d in decisions:
        action = "skip (manual)" if d.skipped_manual else ("update" if d.needs_update else "unchanged")
        rows.append(
            (
                d.window_id,
                "on" if d.automatic_rename == "1" else "off",
                d.pane_cmd,
                d.provider,
                d.raw_title or "-",
                d.compact_title or "-",
                action,
            )
        )

    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    widths[4] = min(widths[4], 36)

    def fmt_row(vals: tuple[str, ...]) -> str:
        cells: list[str] = []
        for i, val in enumerate(vals):
            cell = val[: widths[i] - 1] + "…" if len(val) > widths[i] else val
            cells.append(cell.ljust(widths[i]))
        return "  ".join(cells)

    lines = [fmt_row(headers), fmt_row(tuple("-" * w for w in widths))]
    lines.extend(fmt_row(r) for r in rows)
    if session_renames:
        lines.append("")
        lines.append("Pending numeric session renames:")
        for sid, new_name in session_renames:
            lines.append(f"  {sid} -> {new_name}")
    return "\n".join(lines)


def _contract_home(path: str) -> str:
    home = os.path.expanduser("~")
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


def _run_doctor(client: TmuxClient, config: Config) -> str:
    inspector = ProcessInspector()
    tmux_ver = client.version() or "not found"
    opts = client.get_global_options()

    lines = [
        f"tmux-auto-rename {__version__}",
        f"Python:   {sys.version.split()[0]}",
        f"tmux:     {tmux_ver}",
        f"Backend:  {inspector.backend_name}",
        f"Max cols: {config.max_cols} | Interval: {config.interval}s | Git root: {config.git_root} | Session rename: {config.rename_sessions}",
        "",
        "Local metadata stores:",
    ]
    stores = [
        ("agy", config.agy_db_path, "file"),
        ("claude", config.claude_dir, "dir"),
        ("codex", config.codex_dir, "dir"),
        ("opencode", config.opencode_db_path, "file"),
        ("gemini", config.gemini_dir, "dir"),
    ]
    for name, path, kind in stores:
        exists = os.path.isfile(path) if kind == "file" else os.path.isdir(path)
        readable = os.access(path, os.R_OK) if exists else False
        state = "found (readable)" if readable else ("found (not readable)" if exists else "not present")
        lines.append(f"  - {name:<9} {_contract_home(path):<52} [{state}]")

    lines.append("")
    lines.append("tmux integration:")
    fmt_res = client.run(["show-option", "-gwv", "automatic-rename-format"])
    auto_fmt = fmt_res.stdout.strip() if fmt_res.returncode == 0 and fmt_res.stdout.strip() else "<default>"
    lines.append(f"  - automatic-rename-format: {auto_fmt}")
    lines.append(f"  - status-right:            {opts.get('status-right', '<default>')}")
    hooks_res = client.run(["show-hooks", "-g"])
    if hooks_res.returncode == 0 and hooks_res.stdout.strip():
        relevant = [ln.strip() for ln in hooks_res.stdout.splitlines() if "auto-rename" in ln or "after-new-window" in ln]
        if relevant:
            lines.append("  - relevant hooks:")
            for h in relevant[:8]:
                lines.append(f"      {h}")
    else:
        lines.append("  - tmux server not running or no global hooks configured")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    client = TmuxClient(socket_name=args.socket)
    tmux_opts = client.get_global_options()
    config = Config.from_sources(tmux_opts)
    if args.max_cols is not None:
        config.max_cols = max(6, args.max_cols)
    if args.rename_sessions:
        config.rename_sessions = True

    if args.doctor:
        print(_run_doctor(client, config))
        return 0

    if args.status_hook:
        return _handle_status_hook(client, config, args.socket, args.rename_sessions)

    if args.dry_run or args.json:
        decisions, session_renames = sync_once(
            tmux=client,
            config=config,
            apply=False,
        )
        if args.json:
            payload = {
                "version": __version__,
                "windows": [d.to_dict() for d in decisions],
                "session_renames": [{"session_id": sid, "new_name": name} for sid, name in session_renames],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(_format_dry_run_table(decisions, session_renames))
        return 0

    sync_once(tmux=client, config=config, apply=True)
    return 0
