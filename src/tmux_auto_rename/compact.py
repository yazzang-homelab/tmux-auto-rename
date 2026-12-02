"""Display-width-aware title compaction and sanitization utilities."""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

DEFAULT_STOPWORDS: frozenset[str] = frozenset(
    {
        "and",
        "or",
        "the",
        "a",
        "an",
        "for",
        "to",
        "in",
        "on",
        "of",
        "with",
        "from",
        "by",
        "via",
        "using",
        "into",
        "at",
    }
)

GENERIC_APP_TITLES: frozenset[str] = frozenset(
    {
        "claude",
        "claude code",
        "codex",
        "openai codex",
        "gemini",
        "gemini cli",
        "opencode",
        "antigravity",
        "agy",
        "tmux",
    }
)

_CONTROL_AND_TMUX_RE = re.compile(r"[\x00-\x1f\x7f#\[\]]+")
_USER_HOST_TITLE_RE = re.compile(r"^[^@\s]+@[^:\s]+:")
# Strip leading spinners (Braille U+2800-U+28FF), dingbats/status symbols, emojis,
# variation selectors, and punctuation prefixes while keeping Unicode word chars and ~ / .
_LEADING_DECORATIONS_RE = re.compile(r"^[^\w~./]+", re.UNICODE)


def disp_width(text: str) -> int:
    """Return terminal display column width counting wide/fullwidth East Asian chars as 2."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def slice_width(text: str, max_w: int) -> str:
    """Slice *text* so its terminal display width does not exceed *max_w*."""
    if max_w <= 0:
        return ""
    out: list[str] = []
    width = 0
    for ch in text:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if width + cw > max_w:
            break
        out.append(ch)
        width += cw
    return "".join(out)


def sanitize(text: str) -> str:
    """Remove control characters and tmux format delimiters, collapsing whitespace."""
    cleaned = _CONTROL_AND_TMUX_RE.sub(" ", text)
    return " ".join(cleaned.split())


def strip_leading_decorations(text: str) -> str:
    """Strip leading spinners, status icons, and punctuation prefixes."""
    s = sanitize(text)
    if not s:
        return ""
    stripped = _LEADING_DECORATIONS_RE.sub("", s).strip()
    return stripped


def compact_title(
    raw: str,
    max_cols: int = 18,
    stopwords: Iterable[str] | None = None,
) -> str:
    """Compact *raw* title to at most *max_cols* terminal display columns."""
    s = sanitize(raw)
    if not s:
        return ""
    if max_cols <= 1:
        return slice_width(s, max(1, max_cols))
    if disp_width(s) <= max_cols:
        return s

    active_stop = DEFAULT_STOPWORDS if stopwords is None else {w.lower() for w in stopwords}
    tokens = s.split(" ")
    words = [w for w in tokens if w.lower() not in active_stop] or tokens
    joined = " ".join(words)
    if disp_width(joined) <= max_cols:
        return joined

    acc: list[str] = []
    width = 0
    for word in words:
        ww = disp_width(word)
        sep = 1 if acc else 0
        if width + sep + ww <= max_cols:
            acc.append(word)
            width += sep + ww
        else:
            break

    min_keep = min(6, max(1, max_cols // 2))
    if acc and width >= min_keep:
        return " ".join(acc)

    return slice_width(joined, max_cols - 1) + "…"


def meaningful_pane_title(pane_title: str, hostname: str) -> str:
    """Extract a meaningful window label from an application pane title, or return ''."""
    pt = sanitize(pane_title)
    if not pt:
        return ""
    host_short = hostname.split(".")[0] if hostname else ""
    if pt in (hostname, host_short, "localhost"):
        return ""
    if _USER_HOST_TITLE_RE.match(pt):
        return ""
    pt = strip_leading_decorations(pt)
    if not pt:
        return ""
    if pt.lower() in GENERIC_APP_TITLES:
        return ""
    if pt in (hostname, host_short, "localhost"):
        return ""
    return pt
