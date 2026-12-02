"""OpenAI Codex CLI title provider."""

from __future__ import annotations

import glob
import os
import re
import sqlite3

from tmux_auto_rename.providers import (
    WindowContext,
    matches_tool_name,
    safe_json_loads,
    tail_read_lines,
)

_ROLLOUT_RE = re.compile(r"(?:\.codex|codex)/sessions/.*/rollout-.*-([0-9a-fA-F-]{36})\.jsonl$")
_GENERIC_ROLLOUT_RE = re.compile(r"/sessions/.*/rollout-.*-([0-9a-fA-F-]{36})\.jsonl$")


class CodexProvider:
    """Resolve OpenAI Codex CLI thread title from FDs, session_index.jsonl, and state SQLite."""

    name = "codex"

    def matches(self, ctx: WindowContext) -> bool:
        return matches_tool_name(ctx, "codex", extra_exe_substrings=("/codex/",))

    def resolve(self, ctx: WindowContext) -> str | None:
        thread_id = self._find_thread_id(ctx.open_files(), ctx.config.codex_dir)
        codex_dir = ctx.config.codex_dir

        if thread_id:
            idx_title = self._lookup_session_index(codex_dir, thread_id)
            if idx_title:
                return idx_title
            db_title = self._lookup_state_sqlite(ctx, codex_dir, thread_id=thread_id, cwd=None)
            if db_title:
                return db_title

        if ctx.config.cwd_fallback and ctx.pane_path:
            db_title = self._lookup_state_sqlite(ctx, codex_dir, thread_id=None, cwd=ctx.pane_path)
            if db_title:
                return db_title

        osc = ctx.osc_fallback()
        if osc:
            return osc
        sticky = ctx.sticky_title(self.name)
        if sticky:
            return sticky
        return ctx.app_fallback(self.name)

    @staticmethod
    def _find_thread_id(open_files: list[str], codex_dir: str = "") -> str | None:
        norm_dir = os.path.abspath(codex_dir) + os.sep if codex_dir else ""
        for target in open_files:
            m = _ROLLOUT_RE.search(target)
            if m:
                return m.group(1)
            if norm_dir and target.startswith(norm_dir):
                m2 = _GENERIC_ROLLOUT_RE.search(target)
                if m2:
                    return m2.group(1)
        return None

    @staticmethod
    def _lookup_session_index(codex_dir: str, thread_id: str) -> str:
        index_path = os.path.join(codex_dir, "session_index.jsonl")
        if not os.path.isfile(index_path):
            return ""
        for line in reversed(tail_read_lines(index_path)):
            obj = safe_json_loads(line)
            if not obj:
                continue
            row_id = obj.get("id") or obj.get("thread_id") or obj.get("session_id")
            if row_id == thread_id:
                for key in ("thread_name", "title", "name"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
        return ""

    @staticmethod
    def _lookup_state_sqlite(
        ctx: WindowContext,
        codex_dir: str,
        thread_id: str | None,
        cwd: str | None,
    ) -> str:
        candidates = glob.glob(os.path.join(codex_dir, "state_*.sqlite"))
        if not candidates:
            return ""
        candidates.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0.0, reverse=True)
        for db_path in candidates:
            con = ctx.cache.sqlite_ro(db_path)
            if con is None:
                continue
            try:
                has_threads = con.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='threads'"
                ).fetchone()
                if not has_threads:
                    continue
                cols = {row[1] for row in con.execute("PRAGMA table_info(threads)").fetchall()}
                if "title" not in cols:
                    continue
                if thread_id and "id" in cols:
                    row = con.execute(
                        "SELECT title FROM threads WHERE id = ? AND title IS NOT NULL AND title != '' LIMIT 1",
                        (thread_id,),
                    ).fetchone()
                    if row and row[0]:
                        return str(row[0]).strip()
                elif cwd and "cwd" in cols:
                    order_col = "updated_at" if "updated_at" in cols else "rowid"
                    row = con.execute(
                        f"SELECT title FROM threads WHERE cwd = ? AND title IS NOT NULL AND title != '' "
                        f"ORDER BY {order_col} DESC LIMIT 1",
                        (os.path.abspath(cwd),),
                    ).fetchone()
                    if row and row[0]:
                        return str(row[0]).strip()
            except sqlite3.Error:
                continue
        return ""
