"""Tests for display-width compaction, sanitization, and title cleanup."""

from __future__ import annotations

from tmux_auto_rename.compact import (
    compact_title,
    disp_width,
    meaningful_pane_title,
    sanitize,
    slice_width,
    strip_leading_decorations,
)


def test_disp_width_and_slice_width_cjk() -> None:
    assert disp_width("abc") == 3
    assert disp_width("한글") == 4
    assert disp_width("한a글") == 5
    assert disp_width("日本語") == 6
    assert disp_width("中文test") == 8

    assert slice_width("한글테스트", 4) == "한글"
    assert slice_width("한글테스트", 5) == "한글"
    assert slice_width("a한b글", 4) == "a한b"
    assert slice_width("abc", 0) == ""


def test_sanitize_strips_tmux_format_and_control_chars() -> None:
    raw = "Fix #[fg=red]bug\x00\n\t  now"
    assert sanitize(raw) == "Fix fg=red bug now"


def test_strip_leading_decorations() -> None:
    assert strip_leading_decorations("✳ Refactor auth middleware") == "Refactor auth middleware"
    assert strip_leading_decorations("⠋⠙⠹ Building project") == "Building project"
    assert strip_leading_decorations("● ○ ◆ API check") == "API check"
    assert strip_leading_decorations("🤖 ⚡ 배포 준비") == "배포 준비"
    assert strip_leading_decorations("⠋⠙⠹") == ""
    assert strip_leading_decorations("~/workspace") == "~/workspace"


def test_compact_title_stopwords_and_ellipsis() -> None:
    # Stopwords dropped cleanly to fit max_cols
    assert compact_title("Fix the auth bug in the API", max_cols=16) == "Fix auth bug API"
    # Accumulates full words when accumulated width >= min_keep
    assert compact_title("Refactor database connection pool manager", max_cols=18) == "Refactor database"
    # Single very long token triggers slice + ellipsis
    out = compact_title("Supercalifragilisticexpialidocious", max_cols=12)
    assert disp_width(out) <= 12
    assert out.endswith("…")
    # CJK width respects column budget
    ko = compact_title("이음오피스 리팩터링 작업 진행", max_cols=14)
    assert disp_width(ko) <= 14


def test_meaningful_pane_title_filters_noise() -> None:
    assert meaningful_pane_title("", "devbox") == ""
    assert meaningful_pane_title("devbox", "devbox") == ""
    assert meaningful_pane_title("devbox.local", "devbox.local") == ""
    assert meaningful_pane_title("localhost", "devbox") == ""
    assert meaningful_pane_title("alice@devbox:~/projects/app", "devbox") == ""
    assert meaningful_pane_title("✳ Claude Code", "devbox") == ""
    assert meaningful_pane_title("⠐ OpenAI Codex", "devbox") == ""
    assert meaningful_pane_title("Gemini CLI", "devbox") == ""
    assert meaningful_pane_title("OpenCode", "devbox") == ""
    assert meaningful_pane_title("✳ Fix JWT expiration", "devbox") == "Fix JWT expiration"
