"""Gemini CLI title provider."""

from __future__ import annotations

import glob
import json
import os
import time

from tmux_auto_rename.providers import WindowContext, matches_tool_name


class GeminiCliProvider:
    """Resolve Gemini CLI session title from OSC pane title or local chat metadata."""

    name = "gemini"

    def matches(self, ctx: WindowContext) -> bool:
        if matches_tool_name(ctx, "agy"):
            return False
        return matches_tool_name(ctx, "gemini", extra_exe_substrings=("/gemini-cli/", "/gemini/"))

    def resolve(self, ctx: WindowContext) -> str | None:
        osc = ctx.osc_fallback()
        if osc:
            return osc
        chat_title = self._lookup_chat_json(ctx)
        if chat_title:
            return chat_title
        sticky = ctx.sticky_title(self.name)
        if sticky:
            return sticky
        return ctx.app_fallback(self.name)

    @staticmethod
    def _lookup_chat_json(ctx: WindowContext) -> str:
        # 1. Open FD directly pointing to a chat JSON file
        for target in ctx.open_files():
            if "/chats/" in target and target.endswith(".json") and os.path.isfile(target):
                title = GeminiCliProvider._read_chat_title(target)
                if title:
                    return title

        if not ctx.config.cwd_fallback:
            return ""

        pattern = os.path.join(ctx.config.gemini_dir, "tmp", "*", "chats", "*.json")
        candidates = glob.glob(pattern)
        if not candidates:
            return ""

        candidates.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0.0, reverse=True)
        norm_cwd = os.path.abspath(ctx.pane_path) if ctx.pane_path else ""
        now = time.time()

        # Pass 1: explicit CWD match in metadata
        for path in candidates[:20]:
            title, cwd = GeminiCliProvider._read_chat_meta(path)
            if title and cwd and norm_cwd and os.path.abspath(cwd) == norm_cwd:
                return title

        # Pass 2: recent active chat file (last 60 seconds)
        for path in candidates[:5]:
            try:
                if now - os.path.getmtime(path) > 60.0:
                    break
            except OSError:
                continue
            title = GeminiCliProvider._read_chat_title(path)
            if title:
                return title
        return ""

    @staticmethod
    def _read_chat_meta(path: str) -> tuple[str, str]:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError):
            return "", ""
        if not isinstance(data, dict):
            return "", ""
        title = ""
        for key in ("title", "summary", "sessionTitle"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                title = val.strip()
                break
        cwd = ""
        for key in ("cwd", "projectRoot", "workspacePath", "directory"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                cwd = val.strip()
                break
        return title, cwd

    @staticmethod
    def _read_chat_title(path: str) -> str:
        title, _ = GeminiCliProvider._read_chat_meta(path)
        return title
