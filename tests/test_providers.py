"""Unit tests for all title resolution providers using isolated temp fixtures."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from tmux_auto_rename.config import Config
from tmux_auto_rename.proc import ProcessInfo, ProcessInspector
from tmux_auto_rename.providers import RunCache, WindowContext
from tmux_auto_rename.providers.agy import AntigravityProvider
from tmux_auto_rename.providers.claude import ClaudeCodeProvider
from tmux_auto_rename.providers.codex import CodexProvider
from tmux_auto_rename.providers.gemini import GeminiCliProvider
from tmux_auto_rename.providers.generic import GenericProgramProvider
from tmux_auto_rename.providers.opencode import OpenCodeProvider
from tmux_auto_rename.providers.shell import ShellProvider
from tmux_auto_rename.providers.ssh import SshProvider


class FakeInspector(ProcessInspector):
    """Deterministic in-memory ProcessInspector for provider unit tests."""

    def __init__(
        self,
        tree: list[int] | None = None,
        open_files: list[str] | None = None,
        infos: dict[int, ProcessInfo] | None = None,
    ) -> None:
        super().__init__(proc_root="/nonexistent-proc", platform="linux")
        self._tree = tree or [100]
        self._open_files = open_files or []
        self._infos = infos or {}

    def get_tpgid(self, pane_pid: int) -> int:
        return self._tree[0]

    def get_process_tree(self, root_pid: int, max_depth: int = 2, max_pids: int = 32) -> list[int]:
        return list(self._tree)

    def get_open_files(self, pids: list[int]) -> list[str]:
        return list(self._open_files)

    def get_process_info(self, pid: int) -> ProcessInfo:
        return self._infos.get(pid, ProcessInfo(pid=pid))


def make_ctx(
    tmp_path: Path,
    *,
    pane_cmd: str = "zsh",
    pane_path: str | None = None,
    pane_title: str = "",
    cur_title: str = "",
    cur_pid: str = "",
    fg_pid: int = 100,
    fg_info: ProcessInfo | None = None,
    open_files: list[str] | None = None,
    tree: list[int] | None = None,
    config: Config | None = None,
) -> WindowContext:
    home = str(tmp_path / "home")
    os.makedirs(home, exist_ok=True)
    cfg = config or Config(
        agy_db_path=str(tmp_path / "agy" / "conversation_summaries.db"),
        claude_dir=str(tmp_path / "claude"),
        codex_dir=str(tmp_path / "codex"),
        opencode_db_path=str(tmp_path / "opencode" / "opencode.db"),
        gemini_dir=str(tmp_path / "gemini"),
    )
    info = fg_info or ProcessInfo(pid=fg_pid, comm=pane_cmd)
    inspector = FakeInspector(tree=tree or [fg_pid], open_files=open_files or [], infos={fg_pid: info})
    return WindowContext(
        window_id="@1",
        session_id="$0",
        session_name="work",
        automatic_rename="1",
        pane_pid=50,
        fg_pid=fg_pid,
        pane_cmd=pane_cmd,
        pane_path=pane_path or home,
        pane_title=pane_title,
        cur_title=cur_title,
        cur_pid=cur_pid,
        fg_info=info,
        inspector=inspector,
        config=cfg,
        hostname="devbox",
        home=home,
        cache=RunCache(),
    )


def test_agy_provider_prefers_lock_and_parent_conversation(tmp_path: Path) -> None:
    db_path = tmp_path / "agy" / "conversation_summaries.db"
    db_path.parent.mkdir(parents=True)
    cid_parent = "11111111-1111-1111-1111-111111111111"
    cid_child = "22222222-2222-2222-2222-222222222222"

    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE conversation_summaries ("
        "conversation_id TEXT, title TEXT, preview TEXT, "
        "parent_conversation_id TEXT, last_modified_time TEXT)"
    )
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, '', '2026-12-01T10:00:00Z')",
        (cid_parent, "Main Auth Refactor", "preview parent"),
    )
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, '2026-12-01T12:00:00Z')",
        (cid_child, "Subagent Search", "preview child", cid_parent),
    )
    con.commit()
    con.close()

    ctx = make_ctx(
        tmp_path,
        pane_cmd="agy",
        open_files=[
            f"/tmp/conversations/{cid_child}.db",
            f"/tmp/presence/{cid_parent}.lock",
        ],
    )
    provider = AntigravityProvider()
    assert provider.matches(ctx)
    assert provider.resolve(ctx) == "Main Auth Refactor"
    ctx.cache.close()


def test_agy_provider_sticky_and_fallback(tmp_path: Path) -> None:
    provider = AntigravityProvider()
    # Sticky title preserved when same fg_pid and DB has no match yet
    ctx_sticky = make_ctx(tmp_path, pane_cmd="agy", fg_pid=42, cur_pid="42", cur_title="Existing Task")
    assert provider.resolve(ctx_sticky) == "Existing Task"

    # Fallback when outside $HOME
    proj = tmp_path / "proj"
    proj.mkdir()
    ctx_dir = make_ctx(tmp_path, pane_cmd="agy", pane_path=str(proj))
    assert provider.resolve(ctx_dir) == "agy:proj"


def test_claude_provider_matches_versioned_binary_and_node_wrapper(tmp_path: Path) -> None:
    provider = ClaudeCodeProvider()

    # Versioned binary name like `2.1.334` inside `/claude/`
    ctx_ver = make_ctx(
        tmp_path,
        pane_cmd="2.1.334",
        fg_info=ProcessInfo(pid=100, comm="2.1.334", exe="/opt/local/share/claude/versions/2.1.334"),
    )
    assert provider.matches(ctx_ver)

    # Node wrapper
    ctx_node = make_ctx(
        tmp_path,
        pane_cmd="node",
        fg_info=ProcessInfo(
            pid=100,
            comm="node",
            exe="/usr/bin/node",
            cmdline=["node", "/usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js"],
        ),
    )
    assert provider.matches(ctx_node)


def test_claude_provider_jsonl_priority_and_cwd_fallback(tmp_path: Path) -> None:
    provider = ClaudeCodeProvider()
    project_dir = tmp_path / "work" / "my_app"
    project_dir.mkdir(parents=True)
    slug = "-".join(["", *str(project_dir).lstrip("/").split("/")]).replace("_", "-")
    claude_proj = tmp_path / "claude" / "projects" / slug
    claude_proj.mkdir(parents=True)

    sid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    jsonl = claude_proj / f"{sid}.jsonl"
    jsonl.write_text(
        "\n".join(
            [
                json.dumps({"type": "summary", "summary": "Initial Summary"}),
                json.dumps({"type": "ai-title", "aiTitle": "AI Generated Title", "sessionId": sid}),
                json.dumps({"type": "custom-title", "customTitle": "User Renamed Task", "sessionId": sid}),
            ]
        ),
        encoding="utf-8",
    )

    # 1. Open FD directly pointing to JSONL
    ctx_fd = make_ctx(tmp_path, pane_cmd="claude", pane_path=str(project_dir), open_files=[str(jsonl)])
    assert provider.resolve(ctx_fd) == "User Renamed Task"

    # 2. PID session file pointing to same sessionId + ai-title without custom-title
    jsonl_ai = claude_proj / "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb.jsonl"
    jsonl_ai.write_text(
        json.dumps({"type": "summary", "summary": "Older Summary"})
        + "\n"
        + json.dumps({"type": "ai-title", "aiTitle": "OAuth Token Refresh", "sessionId": "bbbb"})
        + "\n",
        encoding="utf-8",
    )
    sessions_dir = tmp_path / "claude" / "sessions"
    sessions_dir.mkdir(parents=True)
    (sessions_dir / "100.json").write_text(
        json.dumps({"pid": 100, "sessionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"}),
        encoding="utf-8",
    )
    ctx_pid = make_ctx(tmp_path, pane_cmd="claude", pane_path=str(project_dir), fg_pid=100)
    assert provider.resolve(ctx_pid) == "OAuth Token Refresh"

    # 3. Spinner-stripped OSC title fallback when no transcript exists
    ctx_osc = make_ctx(tmp_path, pane_cmd="claude", fg_pid=999, pane_title="⠐ Fixing CI pipeline")
    assert provider.resolve(ctx_osc) == "Fixing CI pipeline"


def test_codex_provider_index_and_sqlite(tmp_path: Path) -> None:
    provider = CodexProvider()
    codex_dir = tmp_path / "codex"
    codex_dir.mkdir(parents=True)
    tid = "cccccccc-cccc-cccc-cccc-cccccccccccc"
    rollout = codex_dir / "sessions" / "2026" / "12" / "02" / f"rollout-2026-12-02T01-00-00-{tid}.jsonl"
    rollout.parent.mkdir(parents=True)
    rollout.write_text("{}\n", encoding="utf-8")

    # 1. session_index.jsonl match
    (codex_dir / "session_index.jsonl").write_text(
        json.dumps({"id": tid, "thread_name": "Build retry queue"}) + "\n",
        encoding="utf-8",
    )
    ctx_idx = make_ctx(tmp_path, pane_cmd="codex", open_files=[str(rollout)])
    assert provider.matches(ctx_idx)
    assert provider.resolve(ctx_idx) == "Build retry queue"

    # 2. Fallback to state_5.sqlite threads.title
    (codex_dir / "session_index.jsonl").unlink()
    db_path = codex_dir / "state_5.sqlite"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, cwd TEXT, title TEXT, updated_at INTEGER)")
    con.execute("INSERT INTO threads VALUES (?, ?, ?, 200)", (tid, str(tmp_path), "SQLite Thread Title"))
    con.commit()
    con.close()
    assert provider.resolve(ctx_idx) == "SQLite Thread Title"
    ctx_idx.cache.close()


def test_opencode_provider_session_v2_and_legacy_session(tmp_path: Path) -> None:
    provider = OpenCodeProvider()
    proj = tmp_path / "repo"
    proj.mkdir()

    db_path = tmp_path / "opencode" / "opencode.db"
    db_path.parent.mkdir(parents=True)
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE session_v2 (id TEXT, directory TEXT, title TEXT, time_updated INTEGER)")
    con.execute("INSERT INTO session_v2 VALUES ('s1', ?, 'Old Title', 100)", (str(proj),))
    con.execute("INSERT INTO session_v2 VALUES ('s2', ?, 'OpenCode API Fixes', 200)", (str(proj),))
    con.commit()
    con.close()

    ctx = make_ctx(tmp_path, pane_cmd="opencode", pane_path=str(proj))
    assert provider.matches(ctx)
    assert provider.resolve(ctx) == "OpenCode API Fixes"
    ctx.cache.close()

    # Legacy `session` table schema
    db_path.unlink()
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE session (id TEXT, cwd TEXT, title TEXT, updated_at INTEGER)")
    con.execute("INSERT INTO session VALUES ('s1', ?, 'Legacy OpenCode', 300)", (str(proj),))
    con.commit()
    con.close()

    ctx2 = make_ctx(tmp_path, pane_cmd="opencode", pane_path=str(proj))
    assert provider.resolve(ctx2) == "Legacy OpenCode"
    ctx2.cache.close()


def test_gemini_provider_osc_and_chat_json(tmp_path: Path) -> None:
    provider = GeminiCliProvider()
    proj = tmp_path / "gemproj"
    proj.mkdir()

    chat_dir = tmp_path / "gemini" / "tmp" / "hash123" / "chats"
    chat_dir.mkdir(parents=True)
    chat_file = chat_dir / "session-1.json"
    chat_file.write_text(json.dumps({"cwd": str(proj), "title": "Gemini Schema Review"}), encoding="utf-8")

    ctx = make_ctx(tmp_path, pane_cmd="gemini", pane_path=str(proj))
    assert provider.matches(ctx)
    assert provider.resolve(ctx) == "Gemini Schema Review"

    ctx_osc = make_ctx(tmp_path, pane_cmd="gemini", pane_title="✳ Gemini Streaming Fix")
    assert provider.resolve(ctx_osc) == "Gemini Streaming Fix"


def test_ssh_provider_parses_complex_options() -> None:
    provider = SshProvider()
    cases = [
        (["ssh", "-p", "2222", "-i", "/key", "admin@prod-1"], "ssh:prod-1"),
        (["ssh", "-p2222", "-oStrictHostKeyChecking=no", "--", "deploy@10.0.0.5:22"], "ssh:10.0.0.5"),
        (["ssh", "ssh://ops@db.internal:2200"], "ssh:db.internal"),
        (["ssh"], "ssh"),
    ]
    for argv, expected in cases:
        ctx = WindowContext(
            window_id="@1",
            session_id="$0",
            session_name="0",
            automatic_rename="1",
            pane_pid=10,
            fg_pid=20,
            pane_cmd="ssh",
            pane_path="/tmp",
            pane_title="",
            cur_title="",
            cur_pid="",
            fg_info=ProcessInfo(pid=20, comm="ssh", cmdline=argv),
            inspector=FakeInspector(),
            config=Config(),
            hostname="devbox",
            home="/home/user",
        )
        assert provider.matches(ctx)
        assert provider.resolve(ctx) == expected


def test_shell_provider_home_dir_and_git_root_branch(tmp_path: Path) -> None:
    provider = ShellProvider()

    # $HOME -> ~
    ctx_home = make_ctx(tmp_path, pane_cmd="zsh")
    assert provider.matches(ctx_home)
    assert provider.resolve(ctx_home) == "~"

    # Regular directory -> basename
    sub = tmp_path / "repo" / "packages" / "api"
    sub.mkdir(parents=True)
    (tmp_path / "repo" / ".git").mkdir()
    (tmp_path / "repo" / ".git" / "HEAD").write_text("ref: refs/heads/feat/oauth\n", encoding="utf-8")

    ctx_plain = make_ctx(tmp_path, pane_cmd="bash", pane_path=str(sub))
    assert provider.resolve(ctx_plain) == "api"

    # With git_root + git_branch enabled
    cfg_git = Config(git_root=True, git_branch=True)
    ctx_git = make_ctx(tmp_path, pane_cmd="bash", pane_path=str(sub), config=cfg_git)
    assert provider.resolve(ctx_git) == "repo:feat/oauth"

    # main branch omits :main suffix
    (tmp_path / "repo" / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert provider.resolve(ctx_git) == "repo"


def test_generic_provider_osc_vs_cmd_dir(tmp_path: Path) -> None:
    provider = GenericProgramProvider()
    proj = tmp_path / "backend"
    proj.mkdir()

    ctx_osc = make_ctx(tmp_path, pane_cmd="nvim", pane_path=str(proj), pane_title="nvim main.py")
    assert provider.matches(ctx_osc)
    assert provider.resolve(ctx_osc) == "nvim main.py"

    ctx_cmd = make_ctx(tmp_path, pane_cmd="htop", pane_path=str(proj), pane_title="devbox")
    assert provider.resolve(ctx_cmd) == "htop:backend"

    ctx_home = make_ctx(tmp_path, pane_cmd="htop")
    assert provider.resolve(ctx_home) == "htop"
