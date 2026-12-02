"""Fallback provider for general programs and meaningful OSC pane titles."""

from __future__ import annotations

from tmux_auto_rename.providers import WindowContext


class GenericProgramProvider:
    """Fallback provider using meaningful OSC pane title or `cmd:dir`."""

    name = "generic"

    def matches(self, ctx: WindowContext) -> bool:
        return True

    def resolve(self, ctx: WindowContext) -> str | None:
        osc = ctx.osc_fallback()
        if osc:
            return osc
        cmd = ctx.pane_cmd or ctx.fg_info.comm or "~"
        if ctx.base_dir == "~":
            return cmd
        return f"{cmd}:{ctx.base_dir}"
