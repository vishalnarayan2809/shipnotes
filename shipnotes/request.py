"""Parse a free-text chat request into (owner/name, days)."""
from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_DAYS = 7
MAX_DAYS = 31

_REPO_URL = re.compile(r"github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", re.I)
_REPO_BARE = re.compile(r"(?<![\w./-])([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})(?![\w/])")
_WINDOW = re.compile(
    r"(?:last|past|previous)?\s*(\d{1,3})\s*(day|days|d|week|weeks|w|month|months)\b", re.I
)
_WORD_WINDOW = re.compile(r"\b(?:last|past|this)\s+(day|week|fortnight|month)\b", re.I)


@dataclass
class ParsedRequest:
    repo: str | None
    days: int
    clamped: bool = False


def _clean_name(name: str) -> str:
    name = name.rstrip(".,;:!?)")
    if name.endswith(".git"):
        name = name[:-4]
    return name


def parse_request(text: str) -> ParsedRequest:
    text = text or ""
    repo = None
    m = _REPO_URL.search(text)
    if m:
        repo = f"{m.group(1)}/{_clean_name(m.group(2))}"
    else:
        for m in _REPO_BARE.finditer(text):
            owner, name = m.group(1), _clean_name(m.group(2))
            # skip things like "2/3" or "and/or"
            if owner.isdigit() or name.isdigit() or name.lower() in {"or", "and"}:
                continue
            repo = f"{owner}/{name}"
            break

    days = DEFAULT_DAYS
    w = _WINDOW.search(text)
    if w:
        n, unit = int(w.group(1)), w.group(2).lower()
        if unit.startswith("w"):
            n *= 7
        elif unit.startswith("m"):
            n *= 30
        days = n
    else:
        ww = _WORD_WINDOW.search(text)
        if ww:
            days = {"day": 1, "week": 7, "fortnight": 14, "month": 30}[ww.group(1).lower()]

    clamped = False
    if days < 1:
        days, clamped = 1, True
    if days > MAX_DAYS:
        days, clamped = MAX_DAYS, True
    return ParsedRequest(repo=repo, days=days, clamped=clamped)
