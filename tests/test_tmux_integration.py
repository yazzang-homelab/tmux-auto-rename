"""Headless end-to-end integration tests against a real isolated tmux server."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BIN_PATH = REPO_ROOT / "bin" / "tmux-auto-rename"
PLUGIN_PATH = REPO_ROOT / "auto-rename.tmux"


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux binary is not installed")
def test_headless_tmux_plugin_lifecycle_and_manual_protection(tmp_path: Path) -> None:
    socket_name = f"tmux-auto-rename-test-{os.getpid()}"
    work_dir = tmp_path / "demo_workspace"
    work_dir.mkdir()

    def tmux_cmd(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["tmux", "-L", socket_name, *args],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )

    try:
        # Start an isolated headless tmux server ignoring user ~/.tmux.conf
        start = tmux_cmd("-f", "/dev/null", "new-session", "-d", "-s", "0", "-c", str(work_dir))
        assert start.returncode == 0, start.stderr

        # Load the TPM plugin script inside the isolated tmux server
        run_plugin = tmux_cmd("run-shell", str(PLUGIN_PATH))
        assert run_plugin.returncode == 0, run_plugin.stderr

        # Give background hook a moment, then run explicit --once on isolated socket
        time.sleep(0.2)
        once = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--once"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert once.returncode == 0, once.stderr

        # Wait for tmux's internal automatic-rename timer (NAME_INTERVAL ~500ms)
        deadline = time.monotonic() + 3.0
        win_name, auto_flag, auto_title = "", "", ""
        while time.monotonic() < deadline:
            res_name = tmux_cmd(
                "display-message", "-p", "-t", "0:0", "#{window_name}|#{automatic-rename}|#{@auto_title}"
            )
            assert res_name.returncode == 0, res_name.stderr
            win_name, auto_flag, auto_title = res_name.stdout.strip().split("|")
            if win_name == "demo_workspace":
                break
            time.sleep(0.05)

        assert auto_flag == "1"
        assert auto_title == "demo_workspace"
        assert win_name == "demo_workspace"

        # Verify manual rename flips automatic-rename off and stays protected
        ren = tmux_cmd("rename-window", "-t", "0:0", "manual-pin")
        assert ren.returncode == 0, ren.stderr
        once2 = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--once"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert once2.returncode == 0, once2.stderr
        res_manual = tmux_cmd("display-message", "-p", "-t", "0:0", "#{window_name}|#{automatic-rename}")
        assert res_manual.stdout.strip() == "manual-pin|0"

        # Verify --dry-run, --json, and --doctor commands
        dry = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--dry-run"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert dry.returncode == 0
        assert "skip (manual)" in dry.stdout

        js = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--json"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert js.returncode == 0
        payload = json.loads(js.stdout)
        assert payload["windows"][0]["skipped_manual"] is True

        doc = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--doctor"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert doc.returncode == 0
        assert "tmux-auto-rename" in doc.stdout
        assert "Backend:" in doc.stdout

        # Verify --rename-sessions renames numeric session "0" -> "demo_workspace"
        ren_sess = subprocess.run(
            [str(BIN_PATH), "--socket", socket_name, "--rename-sessions", "--once"],
            text=True,
            capture_output=True,
            timeout=5.0,
            check=False,
        )
        assert ren_sess.returncode == 0
        sess_out = tmux_cmd("list-sessions", "-F", "#{session_name}")
        assert sess_out.stdout.strip() == "demo_workspace"
    finally:
        tmux_cmd("kill-server")
