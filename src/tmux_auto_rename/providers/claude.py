"""Claude Code title provider."""

from __future__ import annotations

import glob
import json
import os
import re

from tmux_auto_rename.providers import (
    WindowContext,
    matches_tool_name,
    safe_json_loads,
    tail_read_lines,
)

_CLAUDE_JSONL_RE = re.compile(r"(?:\.claude|projects)/[^/]+/([0-9a-fA-F-]+)\.jsonl$")
_CLAUDE_ENV_RE = re.compile(r"(?:\.claude/)?session-env/([0-9a-fA-F-]+)(?:/|$)")


class ClaudeCodeProvider:
    """Resolve Claude Code session title from local JSONL transcripts, PID metadata, or OSC title."""

    name = "claude"

    def matches(self, ctx: WindowContext) -> bool:
        return matches_tool_name(ctx, "claude", extra_exe_substrings=("/claude/",))

    def resolve(self, ctx: WindowContext) -> str | None:
        jsonl_path, pid_title = self._locate_session(ctx)
        if jsonl_path:
            title = self._extract_jsonl_title(jsonl_path)
            if title:
                return title
        if pid_title:
            return pid_title
        osc = ctx.osc_fallback()
        if osc:
            return osc
        sticky = ctx.sticky_title(self.name)
        if sticky:
            return sticky
        return ctx.app_fallback(self.name)

    def _locate_session(self, ctx: WindowContext) -> tuple[str | None, str]:
        claude_dir = ctx.config.claude_dir
        session_id: str | None = None

        # 1. Exact open FD match (direct .jsonl transcript or session-env/<uuid>)
        norm_claude = os.path.abspath(claude_dir) + os.sep if claude_dir else ""
        for target in ctx.open_files():
            if "/projects/" in target or (norm_claude and target.startswith(norm_claude)):
                m_jsonl = _CLAUDE_JSONL_RE.search(target)
                if m_jsonl and os.path.isfile(target):
                    return target, ""
            if ".claude/session-env/" in target or (norm_claude and target.startswith(norm_claude)):
                m_env = _CLAUDE_ENV_RE.search(target)
                if m_env and not session_id:
                    session_id = m_env.group(1)

        # 2. PID session file (~/.claude/sessions/<pid>.json)
        pid_title = ""
        for pid in ctx.process_tree():
            pid_file = os.path.join(claude_dir, "sessions", f"{pid}.json")
            if not os.path.isfile(pid_file):
                continue
            try:
                with open(pid_file, "r", encoding="utf-8", errors="replace") as f:
                    data = json.load(f)
            except (OSError, ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            for key in ("customTitle", "aiTitle", "title", "name"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    pid_title = val.strip()
                    break
            sid = data.get("sessionId")
            if isinstance(sid, str) and sid.strip() and not session_id:
                session_id = sid.strip()
            if session_id or pid_title:
                break

        if session_id:
            found = self._find_jsonl_by_session_id(claude_dir, ctx.pane_path, session_id)
            if found:
                return found, pid_title

        # 3. Encoded CWD fallback
        if ctx.config.cwd_fallback and ctx.pane_path:
            found = self._find_latest_jsonl_for_cwd(claude_dir, ctx.pane_path)
            if found:
                return found, pid_title

        return None, pid_title

    @staticmethod
    def _candidate_project_dirs(claude_dir: str, pane_path: str) -> list[str]:
        projects_root = os.path.join(claude_dir, "projects")
        if not os.path.isdir(projects_root) or not pane_path:
            return []
        norm = os.path.abspath(pane_path)
        candidates = [
            re.sub(r"[^a-zA-Z0-9]", "-", norm),
            norm.replace("/", "-"),
            norm.replace("/", "-").replace("_", "-"),
        ]
        dirs: list[str] = []
        seen: set[str] = set()
        for slug in candidates:
            if not slug or slug in seen:
                continue
            seen.add(slug)
            p = os.path.join(projects_root, slug)
            if os.path.isdir(p):
                dirs.append(p)
        return dirs

    def _find_jsonl_by_session_id(self, claude_dir: str, pane_path: str, session_id: str) -> str | None:
        for pdir in self._candidate_project_dirs(claude_dir, pane_path):
            candidate = os.path.join(pdir, f"{session_id}.jsonl")
            if os.path.isfile(candidate):
                return candidate
        pattern = os.path.join(claude_dir, "projects", "*", f"{session_id}.jsonl")
        matches = glob.glob(pattern)
        return matches[0] if matches else None

    def _find_latest_jsonl_for_cwd(self, claude_dir: str, pane_path: str) -> str | None:
        newest_path: str | None = None
        newest_mtime = -1.0
        for pdir in self._candidate_project_dirs(claude_dir, pane_path):
            try:
                entries = os.listdir(pdir)
            except OSError:
                continue
            for name in entries:
                if not name.endswith(".jsonl"):
                    continue
                full = os.path.join(pdir, name)
                try:
                    mtime = os.path.getmtime(full)
                except OSError:
                    continue
                if mtime > newest_mtime:
                    newest_mtime = mtime
                    newest_path = full
        return newest_path

    @staticmethod
    def _extract_jsonl_title(jsonl_path: str) -> str:
        lines = tail_read_lines(jsonl_path)
        ai_title = ""
        summary = ""
        for line in reversed(lines):
            obj = safe_json_loads(line)
            if not obj:
                continue
            rec_type = obj.get("type")
            if rec_type == "custom-title":
                val = obj.get("customTitle")
                if isinstance(val, str) and val.strip():
                    return val.strip()
            elif rec_type == "ai-title" and not ai_title:
                val = obj.get("aiTitle")
                if isinstance(val, str) and val.strip():
                    ai_title = val.strip()
            elif rec_type == "summary" and not summary:
                val = obj.get("summary")
                if isinstance(val, str) and val.strip():
                    summary = val.strip()
        return ai_title or summary
