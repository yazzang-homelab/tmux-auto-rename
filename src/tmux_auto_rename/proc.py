"""Cross-platform process tree and open file descriptor inspection."""

from __future__ import annotations

import os
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProcessInfo:
    """Minimal process metadata extracted for a foreground PID."""

    pid: int
    comm: str = ""
    exe: str = ""
    cmdline: list[str] = field(default_factory=list)


class ProcessInspector:
    """Inspects foreground processes, trees, and open files on Linux (/proc) and macOS/BSD."""

    def __init__(self, proc_root: str = "/proc", platform: str | None = None) -> None:
        self.proc_root = proc_root
        self.platform = sys.platform if platform is None else platform
        self._use_proc = self.platform.startswith("linux") and os.path.isdir(self.proc_root)
        self._ps_children_map: dict[int, list[int]] | None = None
        self._info_cache: dict[int, ProcessInfo] = {}
        self._files_cache: dict[int, list[str]] = {}

    @property
    def backend_name(self) -> str:
        """Return human-readable OS inspection backend name."""
        return "linux-proc" if self._use_proc else "posix-ps-lsof"

    def get_tpgid(self, pane_pid: int) -> int:
        """Return the foreground process group leader PID for *pane_pid*."""
        if pane_pid <= 0:
            return pane_pid
        if self._use_proc:
            stat_path = os.path.join(self.proc_root, str(pane_pid), "stat")
            try:
                with open(stat_path, "r", encoding="utf-8", errors="replace") as f:
                    data = f.read()
                after = data[data.rfind(")") + 2 :].split()
                tpgid = int(after[5])
                return tpgid if tpgid > 0 else pane_pid
            except (OSError, ValueError, IndexError):
                return pane_pid

        try:
            out = subprocess.check_output(
                ["ps", "-o", "tpgid=", "-p", str(pane_pid)],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            ).strip()
            tpgid = int(out)
            return tpgid if tpgid > 0 else pane_pid
        except (OSError, subprocess.SubprocessError, ValueError):
            return pane_pid

    def get_children(self, pid: int) -> list[int]:
        """Return direct child PIDs of *pid*."""
        if pid <= 0:
            return []
        if self._use_proc:
            children_path = os.path.join(self.proc_root, str(pid), "task", str(pid), "children")
            try:
                with open(children_path, "r", encoding="utf-8", errors="replace") as f:
                    return [int(tok) for tok in f.read().split() if tok.isdigit()]
            except OSError:
                return self._scan_proc_children(pid)

        return self._get_ps_children(pid)

    def _scan_proc_children(self, target_ppid: int) -> list[int]:
        children: list[int] = []
        try:
            entries = os.listdir(self.proc_root)
        except OSError:
            return children
        for entry in entries:
            if not entry.isdigit():
                continue
            stat_path = os.path.join(self.proc_root, entry, "stat")
            try:
                with open(stat_path, "r", encoding="utf-8", errors="replace") as f:
                    data = f.read()
                after = data[data.rfind(")") + 2 :].split()
                if int(after[1]) == target_ppid:
                    children.append(int(entry))
            except (OSError, ValueError, IndexError):
                continue
        return children

    def _get_ps_children(self, target_ppid: int) -> list[int]:
        if self._ps_children_map is None:
            mapping: dict[int, list[int]] = {}
            try:
                out = subprocess.check_output(
                    ["ps", "-eo", "pid=,ppid="],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                )
                for line in out.splitlines():
                    parts = line.split()
                    if len(parts) != 2:
                        continue
                    try:
                        pid_v, ppid_v = int(parts[0]), int(parts[1])
                    except ValueError:
                        continue
                    mapping.setdefault(ppid_v, []).append(pid_v)
            except (OSError, subprocess.SubprocessError):
                mapping = {}
            self._ps_children_map = mapping
        return list(self._ps_children_map.get(target_ppid, []))

    def get_process_tree(self, root_pid: int, max_depth: int = 2, max_pids: int = 32) -> list[int]:
        """Return *root_pid* and descendants up to *max_depth* levels."""
        if root_pid <= 0:
            return []
        result: list[int] = []
        seen: set[int] = set()
        queue: deque[tuple[int, int]] = deque([(root_pid, 0)])
        while queue and len(result) < max_pids:
            pid, depth = queue.popleft()
            if pid in seen:
                continue
            seen.add(pid)
            result.append(pid)
            if depth < max_depth:
                for child in self.get_children(pid):
                    if child not in seen:
                        queue.append((child, depth + 1))
        return result

    def get_process_info(self, pid: int) -> ProcessInfo:
        """Return command name, executable path, and argv for *pid*."""
        if pid in self._info_cache:
            return self._info_cache[pid]
        if pid <= 0:
            return ProcessInfo(pid=pid)

        if self._use_proc:
            base = os.path.join(self.proc_root, str(pid))
            comm = ""
            exe = ""
            cmdline: list[str] = []
            try:
                with open(os.path.join(base, "comm"), "r", encoding="utf-8", errors="replace") as f:
                    comm = f.read().strip()
            except OSError:
                pass
            try:
                exe = os.readlink(os.path.join(base, "exe"))
            except OSError:
                pass
            try:
                with open(os.path.join(base, "cmdline"), "rb") as f:
                    cmdline = [a.decode("utf-8", errors="replace") for a in f.read().split(b"\x00") if a]
            except OSError:
                pass
            info = ProcessInfo(pid=pid, comm=comm, exe=exe, cmdline=cmdline)
            self._info_cache[pid] = info
            return info

        comm = ""
        exe = ""
        cmdline = []
        try:
            out = subprocess.check_output(
                ["ps", "-o", "comm=,args=", "-p", str(pid)],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            ).strip()
            if out:
                parts = out.split(None, 1)
                comm = os.path.basename(parts[0])
                args_str = parts[1] if len(parts) > 1 else parts[0]
                cmdline = args_str.split()
                if cmdline:
                    exe = cmdline[0]
        except (OSError, subprocess.SubprocessError):
            pass
        info = ProcessInfo(pid=pid, comm=comm, exe=exe, cmdline=cmdline)
        self._info_cache[pid] = info
        return info

    def get_open_files(self, pids: list[int]) -> list[str]:
        """Return deduplicated open file paths held by *pids*."""
        if not pids:
            return []

        if self._use_proc:
            seen: set[str] = set()
            paths: list[str] = []
            for pid in pids:
                if pid not in self._files_cache:
                    pid_paths: list[str] = []
                    fd_dir = os.path.join(self.proc_root, str(pid), "fd")
                    try:
                        fds = os.listdir(fd_dir)
                    except OSError:
                        fds = []
                    for fd in fds:
                        try:
                            target = os.readlink(os.path.join(fd_dir, fd))
                        except OSError:
                            continue
                        if target.startswith("/"):
                            pid_paths.append(target)
                    self._files_cache[pid] = pid_paths
                for target in self._files_cache[pid]:
                    if target not in seen:
                        seen.add(target)
                        paths.append(target)
            return paths

        uncached = [p for p in pids if p not in self._files_cache and p > 0]
        if uncached:
            pid_arg = ",".join(str(p) for p in uncached)
            for p in uncached:
                self._files_cache[p] = []
            try:
                out = subprocess.check_output(
                    ["lsof", "-Fpn", "-p", pid_arg],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                )
                cur_pid: int | None = None
                for line in out.splitlines():
                    if line.startswith("p"):
                        try:
                            cur_pid = int(line[1:])
                        except ValueError:
                            cur_pid = None
                    elif line.startswith("n") and cur_pid is not None:
                        target = line[1:]
                        if target.startswith("/"):
                            self._files_cache.setdefault(cur_pid, []).append(target)
            except (OSError, subprocess.SubprocessError):
                pass

        seen = set()
        paths = []
        for pid in pids:
            for target in self._files_cache.get(pid, []):
                if target not in seen:
                    seen.add(target)
                    paths.append(target)
        return paths
