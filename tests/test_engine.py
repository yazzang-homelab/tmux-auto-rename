"""Tests for the decision engine, manual-rename protection, batching, and session renames."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from tmux_auto_rename.config import Config
from tmux_auto_rename.engine import compute_session_renames, compute_updates
from tmux_auto_rename.proc import ProcessInfo, ProcessInspector
from tmux_auto_rename.tmux_io import TmuxClient, TmuxSession, TmuxWindow


class StubInspector(ProcessInspector):
    """Stub inspector mapping pane PIDs to deterministic foreground PIDs."""

    def __init__(self, tpgid_map: dict[int, int]) -> None:
        super().__init__(proc_root="/nonexistent", platform="linux")
        self._tpgid_map = tpgid_map

    def get_tpgid(self, pane_pid: int) -> int:
        return self._tpgid_map.get(pane_pid, pane_pid)

    def get_process_info(self, pid: int) -> ProcessInfo:
        return ProcessInfo(pid=pid)


def test_compute_updates_respects_manual_rename_and_skips_unchanged(tmp_path: Path) -> None:
    home = str(tmp_path / "home")
    proj = str(tmp_path / "proj")
    windows = [
        TmuxWindow("@1", "$0", "0", "0", 10, "zsh", proj, "", "pinned-tab", "10"),
        TmuxWindow("@2", "$0", "0", "1", 20, "zsh", proj, "", "", ""),
        TmuxWindow("@3", "$0", "0", "1", 30, "zsh", home, "", "~", "30"),
    ]
    cfg = Config(max_cols=18)
    inspector = StubInspector({10: 10, 20: 21, 30: 30})
    decisions = compute_updates(windows, cfg, inspector=inspector, home=home, hostname="devbox")

    d1, d2, d3 = decisions
    assert d1.skipped_manual is True
    assert d1.needs_update is False

    assert d2.skipped_manual is False
    assert d2.compact_title == "proj"
    assert d2.fg_pid == 21
    assert d2.needs_update is True

    assert d3.skipped_manual is False
    assert d3.compact_title == "~"
    assert d3.needs_update is False


def test_apply_window_updates_batches_single_tmux_call() -> None:
    client = TmuxClient(socket_name="sock-test", tmux_bin="tmux")
    mock_run = MagicMock()
    mock_run.return_value.returncode = 0
    client.run = mock_run  # type: ignore[method-assign]

    ok = client.apply_window_updates([("@1", "proj", "101"), ("@2", "ssh:host", "202")])
    assert ok is True
    mock_run.assert_called_once()
    args = mock_run.call_args[0][0]
    assert args == [
        "set-option", "-wq", "-t", "@1", "@auto_title", "proj", ";",
        "set-option", "-wq", "-t", "@1", "@auto_pid", "101", ";",
        "set-option", "-wq", "-t", "@1", "automatic-rename", "on", ";",
        "set-option", "-wq", "-t", "@2", "@auto_title", "ssh:host", ";",
        "set-option", "-wq", "-t", "@2", "@auto_pid", "202", ";",
        "set-option", "-wq", "-t", "@2", "automatic-rename", "on",
    ]


def test_compute_session_renames_numeric_only_and_deduplicates(tmp_path: Path) -> None:
    home = str(tmp_path / "home")
    repo = tmp_path / "api-gateway"
    (repo / ".git").mkdir(parents=True)
    sub = repo / "src"
    sub.mkdir()

    sessions = [
        TmuxSession("$0", "0"),
        TmuxSession("$1", "1"),
        TmuxSession("$2", "named-work"),
    ]
    windows = [
        TmuxWindow("@1", "$0", "0", "1", 10, "zsh", str(sub), "", "", ""),
        TmuxWindow("@2", "$1", "1", "1", 20, "zsh", str(repo), "", "", ""),
        TmuxWindow("@3", "$2", "named-work", "1", 30, "zsh", str(repo), "", "", ""),
    ]

    cfg_off = Config(rename_sessions=False)
    assert compute_session_renames(windows, sessions, cfg_off, home=home) == []

    cfg_on = Config(rename_sessions=True)
    renames = compute_session_renames(windows, sessions, cfg_on, home=home)
    assert renames == [
        ("$0", "api-gateway"),
        ("$1", "api-gateway-2"),
    ]


def test_config_parses_tmux_options_and_env() -> None:
    cfg = Config.from_sources(
        tmux_options={
            "@auto_rename_max_cols": "24",
            "@auto_rename_interval": "5.5",
            "@auto_rename_git_root": "on",
            "@auto_rename_git_branch": "true",
            "@auto_rename_sessions": "1",
            "@auto_rename_cwd_fallback": "off",
            "@auto_rename_providers": "claude, ssh, shell",
        },
        env={"TMUX_AUTO_RENAME_MAX_COLS": "10"},
    )
    assert cfg.max_cols == 24
    assert cfg.interval == 5.5
    assert cfg.git_root is True
    assert cfg.git_branch is True
    assert cfg.rename_sessions is True
    assert cfg.cwd_fallback is False
    assert cfg.enabled_providers == ["claude", "ssh", "shell"]
