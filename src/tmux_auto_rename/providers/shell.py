"""Interactive shell directory and optional Git root/branch provider."""

from __future__ import annotations

import os

from tmux_auto_rename.providers import WindowContext, find_git_root_and_branch

SHELL_COMMANDS = frozenset({"bash", "zsh", "sh", "fish", "dash", "nu", "pwsh", "tcsh", "ksh"})


class ShellProvider:
    """Resolve directory or Git repository/branch label for interactive shells."""

    name = "shell"

    def matches(self, ctx: WindowContext) -> bool:
        return ctx.pane_cmd.lower() in SHELL_COMMANDS

    def resolve(self, ctx: WindowContext) -> str | None:
        if ctx.config.git_root and ctx.pane_path:
            root, branch = find_git_root_and_branch(ctx.pane_path)
            if root:
                repo = os.path.basename(root.rstrip("/")) or "/"
                if ctx.config.git_branch and branch and branch not in ("main", "master"):
                    return f"{repo}:{branch}"
                return repo
        return ctx.base_dir
