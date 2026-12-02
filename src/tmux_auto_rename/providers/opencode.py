"""OpenCode CLI title provider."""

from __future__ import annotations

import os
import sqlite3

from tmux_auto_rename.providers import WindowContext, matches_tool_name


class OpenCodeProvider:
    """Resolve OpenCode session title from read-only `opencode.db`."""

    name = "opencode"

    def matches(self, ctx: WindowContext) -> bool:
        return matches_tool_name(ctx, "opencode", extra_exe_substrings=("/opencode/",))

    def resolve(self, ctx: WindowContext) -> str | None:
        title = self._query_opencode_db(ctx)
        if title:
            return title
        osc = ctx.osc_fallback()
        if osc:
            return osc
        sticky = ctx.sticky_title(self.name)
        if sticky:
            return sticky
        return ctx.app_fallback(self.name)

    @staticmethod
    def _query_opencode_db(ctx: WindowContext) -> str:
        con = ctx.cache.sqlite_ro(ctx.config.opencode_db_path)
        if con is None or not ctx.pane_path:
            return ""
        norm_cwd = os.path.abspath(ctx.pane_path)
        try:
            tables = {
                row[0]
                for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for table in ("session_v2", "session"):
                if table not in tables:
                    continue
                cols = {row[1] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}
                title_col = "title" if "title" in cols else ("slug" if "slug" in cols else None)
                dir_col = "directory" if "directory" in cols else ("cwd" if "cwd" in cols else None)
                if not title_col or not dir_col:
                    continue
                order_col = next(
                    (c for c in ("time_updated", "updated_at", "time_created", "created_at") if c in cols),
                    "rowid",
                )
                row = con.execute(
                    f"SELECT {title_col} FROM {table} "
                    f"WHERE {dir_col} = ? AND {title_col} IS NOT NULL AND {title_col} != '' "
                    f"ORDER BY {order_col} DESC LIMIT 1",
                    (norm_cwd,),
                ).fetchone()
                if row and row[0]:
                    return str(row[0]).strip()
        except sqlite3.Error:
            return ""
        return ""
