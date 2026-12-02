"""OpenSSH command-line target parser provider."""

from __future__ import annotations

from tmux_auto_rename.providers import WindowContext

# OpenSSH flags that consume a separate argument token when passed as `-X <arg>`
SSH_OPTS_WITH_ARG = frozenset("bcDEeFIiJLlmOopQRSWw")


class SshProvider:
    """Resolve `ssh:<host>` from OpenSSH foreground cmdline arguments."""

    name = "ssh"

    def matches(self, ctx: WindowContext) -> bool:
        return ctx.pane_cmd.lower() == "ssh" or ctx.fg_info.comm.lower() == "ssh"

    def resolve(self, ctx: WindowContext) -> str | None:
        return parse_ssh_target(ctx.fg_info.cmdline)


def parse_ssh_target(cmdline: list[str]) -> str:
    """Extract `ssh:<host>` from an OpenSSH argv list."""
    if len(cmdline) <= 1:
        return "ssh"
    i = 1
    while i < len(cmdline):
        arg = cmdline[i]
        if arg == "--":
            i += 1
            break
        if arg.startswith("-") and len(arg) >= 2:
            flag = arg[1]
            if flag in SSH_OPTS_WITH_ARG and len(arg) == 2:
                i += 2
            else:
                i += 1
            continue
        host = _extract_host(arg)
        if host:
            return f"ssh:{host}"
        i += 1
    if i < len(cmdline):
        host = _extract_host(cmdline[i])
        if host:
            return f"ssh:{host}"
    return "ssh"


def _extract_host(target: str) -> str:
    s = target.strip()
    if not s:
        return ""
    if s.startswith("ssh://"):
        s = s[len("ssh://") :]
        s = s.split("/", 1)[0]
    if "@" in s:
        s = s.rsplit("@", 1)[-1]
    if s.startswith("[") and "]" in s:
        return s[1 : s.index("]")]
    return s.split(":", 1)[0]
