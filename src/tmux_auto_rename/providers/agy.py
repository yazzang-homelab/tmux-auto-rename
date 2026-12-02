"""Google Antigravity CLI (`agy`) title provider."""

from __future__ import annotations

import re
import sqlite3

from tmux_auto_rename.providers import WindowContext, matches_tool_name

_LOCK_RE = re.compile(r"/presence/([0-9a-f-]{36})\.lock$")
_DB_RE = re.compile(r"/conversations/([0-9a-f-]{36})\.db$")


class AntigravityProvider:
    """Resolve live conversation title for `agy` via open FDs + read-only SQLite DB."""

    name = "agy"

    def matches(self, ctx: WindowContext) -> bool:
        return matches_tool_name(ctx, "agy")

    def resolve(self, ctx: WindowContext) -> str | None:
        cids = self._find_cids(ctx.open_files())
        title = self._query_title(ctx, cids)
        if title:
            return title
        sticky = ctx.sticky_title(self.name)
        if sticky:
            return sticky
        osc = ctx.osc_fallback()
        if osc:
            return osc
        return ctx.app_fallback(self.name)

    @staticmethod
    def _find_cids(open_files: list[str]) -> list[str]:
        locks: list[str] = []
        dbs: list[str] = []
        for target in open_files:
            m1 = _LOCK_RE.search(target)
            if m1 and m1.group(1) not in locks:
                locks.append(m1.group(1))
            m2 = _DB_RE.search(target)
            if m2 and m2.group(1) not in dbs:
                dbs.append(m2.group(1))
        return locks + [cid for cid in dbs if cid not in locks]

    @staticmethod
    def _query_title(ctx: WindowContext, cids: list[str]) -> str:
        if not cids:
            return ""
        con = ctx.cache.sqlite_ro(ctx.config.agy_db_path)
        if con is None:
            return ""
        placeholders = ",".join("?" * len(cids))
        try:
            row = con.execute(
                f"SELECT title, preview FROM conversation_summaries "
                f"WHERE conversation_id IN ({placeholders}) AND parent_conversation_id = '' "
                f"ORDER BY last_modified_time DESC LIMIT 1",
                cids,
            ).fetchone()
            if not row:
                row = con.execute(
                    f"SELECT title, preview FROM conversation_summaries "
                    f"WHERE conversation_id IN ({placeholders}) "
                    f"ORDER BY last_modified_time DESC LIMIT 1",
                    cids,
                ).fetchone()
            if row:
                return (row[0] or "").strip() or (row[1] or "").strip()
        except sqlite3.Error:
            return ""
        return ""
