# Contributing to tmux-auto-rename

Thank you for helping make `tmux-auto-rename` better for tmux and AI CLI users everywhere!

## Development Setup

```bash
git clone https://github.com/yazzang-homelab/tmux-auto-rename.git
cd tmux-auto-rename
python3 -m pip install -e . pytest
pytest -v
bash -n auto-rename.tmux install.sh
```

## Design Principles

1. **Zero external runtime dependencies**: Keep `src/tmux_auto_rename/` strictly on the Python 3.9+ standard library (`sqlite3`, `json`, `re`, `unicodedata`, `subprocess`, etc.) so installation via TPM or `curl` never breaks on missing `pip` packages.
2. **Zero LLM calls & read-only stores**: Never shell out to paid APIs or mutate coding-agent databases. Always open SQLite files with `?mode=ro` and short timeouts.
3. **Cross-platform parity**: Keep Linux `/proc` optimizations in `proc.py` cleanly paired with `ps`/`lsof` fallbacks for macOS and BSD.
4. **Never leak personal paths or hostnames**: All tests and docs must use temporary fixtures (`tmp_path`) and generic host/project names.

## Adding a New Provider

1. Create a module under `src/tmux_auto_rename/providers/<name>.py` implementing `name: str`, `matches(ctx: WindowContext) -> bool`, and `resolve(ctx: WindowContext) -> str | None`.
2. Register it in `DEFAULT_PROVIDER_ORDER` (`config.py`) and `build_providers` (`providers/__init__.py`).
3. Add unit tests with synthetic temporary fixtures in `tests/test_providers.py`.
4. Document the provider in `README.md` and `README.ko.md`.

## Submitting a Pull Request

- Ensure `pytest -v` passes with zero failures.
- Ensure `bash -n auto-rename.tmux install.sh` passes cleanly.
- Keep commits focused and descriptive (e.g., `feat: ...`, `fix: ...`, `docs: ...`).
