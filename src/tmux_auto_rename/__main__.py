"""Module entrypoint for `python -m tmux_auto_rename`."""

from __future__ import annotations

import sys

from tmux_auto_rename.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
