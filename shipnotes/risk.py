"""Deterministic risk heuristics. Always run, so the reviewer list works even if the model is slow."""
from __future__ import annotations

import re

from .models import Change, Risk

LARGE_DIFF = 400  # changed lines (additions + deletions)

_MIGRATION = re.compile(
    r"(^|/)(migrations?|migrate|alembic|db/migrate|prisma/migrations)/|\.sql$|(^|/)schema\.(prisma|rb|sql)$",
    re.I,
)
_DEP_FILES = {
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock",
    "requirements.txt", "pyproject.toml", "poetry.lock", "pipfile", "pipfile.lock", "uv.lock",
    "setup.py", "setup.cfg", "go.mod", "go.sum", "cargo.toml", "cargo.lock", "gemfile",
    "gemfile.lock", "composer.json", "composer.lock", "pom.xml", "build.gradle",
    "build.gradle.kts", "gradle.properties", "mix.exs", "mix.lock", "pubspec.yaml", "pubspec.lock",
}
_LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock", "poetry.lock",
    "pipfile.lock", "uv.lock", "go.sum", "cargo.lock", "gemfile.lock", "composer.lock", "mix.lock",
    "pubspec.lock",
}
_DEP_WORDS = re.compile(r"\b(deps?|dependenc\w*|bump|upgrade|downgrade|pin|unpin|requirements?)\b", re.I)
_DEP_BOTS = {"dependabot[bot]", "renovate[bot]", "dependabot", "renovate"}
_SECURITY_WORDS = {
    "auth", "authn", "authz", "authentication", "authorization", "oauth", "oauth2", "oidc", "saml",
    "jwt", "login", "logout", "session", "password", "passwd", "secret", "credential", "crypto",
    "permission", "rbac", "acl", "csrf", "cors", "security", "sanitize", "sanitizer", "token",
}


def _is_security_path(path: str) -> bool:
    words = re.split(r"[^a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", path).lower())
    return any(w in _SECURITY_WORDS or w.rstrip("s") in _SECURITY_WORDS for w in words)


_CI = re.compile(r"^\.github/workflows/|(^|/)Dockerfile$|^\.gitlab-ci\.yml$", re.I)
_TEST = re.compile(r"(^|/)(tests?|__tests__|spec|specs|e2e)/|[._-](test|spec)\.[a-z]+$|_test\.go$|^test_", re.I)
_DOCS = re.compile(r"\.(md|mdx|rst|txt)$|(^|/)docs?/", re.I)
_API_SURFACE = re.compile(r"\.(proto|graphql|d\.ts)$|(^|/)(openapi|swagger)[^/]*\.(ya?ml|json)$", re.I)
_MAYBE_BREAKING = re.compile(
    r"\b(drop(s|ped)?|remove[sd]?|delete[sd]?)\s+(support|deprecated|python|node|the\s+\w+\s+(option|flag|api|endpoint))"
    r"|\brenamed?\b.*\b(option|flag|api|endpoint|parameter|argument)\b",
    re.I,
)
_BREAKING_TITLE = re.compile(r"^\w+(\([^)]*\))?!:|\bbreaking\b", re.I)


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1].lower()


def _is_dep_file(path: str) -> bool:
    b = _basename(path)
    return b in _DEP_FILES or bool(re.match(r"requirements[\w.-]*\.(txt|in)$", b))


def assess(change: Change) -> list[str]:
    """Return human-readable reasons this change deserves a reviewer's eye (empty if none)."""
    reasons: list[str] = []
    paths = [f.path for f in change.files]
    labels = {lb.lower() for lb in change.labels}

    # Breaking API changes
    if (
        _BREAKING_TITLE.search(change.title)
        or "breaking change" in change.body.lower()
        or any("breaking" in lb for lb in labels)
    ):
        reasons.append("marked as a breaking change")
    elif _MAYBE_BREAKING.search(change.title):
        reasons.append("possibly breaking (drops/removes support or behaviour)")
    api_files = [f for f in change.files if _API_SURFACE.search(f.path)]
    if api_files:
        removed = [f for f in api_files if f.status == "removed" or f.deletions > f.additions]
        if removed:
            reasons.append(f"removes from API definition ({removed[0].path})")
        else:
            reasons.append(f"changes API definition ({api_files[0].path})")

    # Migrations
    mig = [p for p in paths if _MIGRATION.search(p)]
    if mig:
        reasons.append(f"database migration ({mig[0]}{' +' + str(len(mig) - 1) if len(mig) > 1 else ''})")

    # Dependency bumps
    deps = [p for p in paths if _is_dep_file(p)]
    dep_related = (
        change.author.lower() in _DEP_BOTS
        or any(_basename(p) in _LOCKFILES for p in deps)
        or (deps and _DEP_WORDS.search(change.title))
        or any(_basename(p).startswith("requirements") for p in deps)
    )
    if dep_related:
        reasons.append("dependency change" + (f" ({', '.join(sorted({_basename(p) for p in deps})[:3])})" if deps else ""))

    # Auth / security / CI supply-chain
    sec = [p for p in paths if _is_security_path(p)]
    if sec or any(lb in {"security", "auth"} for lb in labels):
        reasons.append("touches auth/security code" + (f" ({sec[0]})" if sec else ""))
    ci = [p for p in paths if _CI.search(p)]
    if ci:
        reasons.append(f"changes CI/build pipeline ({ci[0]})")

    # Large diff with no tests (ignore docs-only and lockfile-only churn)
    code = [f for f in change.files if not _DOCS.search(f.path) and not _is_dep_file(f.path)]
    size = sum(f.additions + f.deletions for f in code)
    if size >= LARGE_DIFF and not any(_TEST.search(p) for p in paths):
        reasons.append(f"large change ({size} lines) with no test files")

    return reasons


def find_risks(changes: list[Change]) -> list[Risk]:
    risks = []
    for c in changes:
        reasons = assess(c)
        if reasons:
            risks.append(Risk(ref=c.ref, title=c.title, url=c.url, reasons=reasons))
    # most reasons first, stable otherwise
    risks.sort(key=lambda r: -len(r.reasons))
    return risks


# ---------- fallback release-note grouping (used when the model is unavailable) ----------

_CC = re.compile(r"^(\w+)(\([^)]*\))?!?:\s*(.+)$")
_NEW_WORDS = re.compile(r"^(add|adds|added|introduce|new|support|implement|enable)\b", re.I)
_FIX_WORDS = re.compile(r"\b(fix|fixes|fixed|bug|crash|regression|resolve|patch)\b", re.I)
_SKIP_TYPES = {"chore", "ci", "build", "test", "tests", "style", "release", "refactor", "revert", "wip"}
_GITMOJI = {
    "✨": "new", "🎉": "new", "🚀": "new",
    "🐛": "fixed", "🚑": "fixed", "🩹": "fixed", "🔒": "fixed",
    "⚡": "improved", "💄": "improved", "♿": "improved", "🌐": "improved", "📝": "improved",
    "🔖": None, "🔨": None, "🔧": None, "👷": None, "💚": None, "⬆": None, "⬇": None, "📌": None,
    "✅": None, "🧪": None, "♻": None, "🎨": None, "🔥": None, "🚨": None, "👥": None, "💸": None,
}
_NOISE = re.compile(
    r"^(update (the )?(release notes|changelog)|release (version )?v?\d|v?\d+\.\d+(\.\d+)?\S*$|"
    r"[\w@/-]+@\d+\.\d+|merge (branch|pull request)|bump version|prepare release)",
    re.I,
)


_TOOLING_FILES = {
    "pytest.ini", "tox.ini", "conftest.py", "noxfile.py", ".gitignore", ".gitattributes", ".dockerignore",
    ".editorconfig", ".pre-commit-config.yaml", "ruff.toml", ".ruff.toml", ".flake8", "mypy.ini", ".pylintrc",
    ".python-version", ".nvmrc", ".node-version", ".tool-versions", ".prettierrc", ".prettierignore",
    ".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintignore", "eslint.config.js", "eslint.config.mjs",
    "jest.config.js", "jest.config.ts", "vitest.config.ts", "vitest.config.js", "codecov.yml", ".coveragerc",
}
_PLANNING_DOCS = {"checklist.md", "todo.md", "contributing.md", "code_of_conduct.md", "changelog.md",
                  "changes.md", "release_notes.md", "maintainers.md"}


def _is_internal_file(path: str) -> bool:
    """Files end users never see: tests, CI, linters and tool config, planning docs."""
    b = _basename(path)
    return bool(_TEST.search(path) or _CI.search(path)) or b in _TOOLING_FILES or b in _PLANNING_DOCS


def _internal_only(change: Change) -> bool:
    """Every file is internal or docs, and at least one is internal (README touch-ups ride along)."""
    files = [f.path for f in change.files]
    return bool(files) and all(_is_internal_file(p) or _DOCS.search(p) for p in files) \
        and any(_is_internal_file(p) for p in files)


def classify(change: Change) -> tuple[str | None, str]:
    """Return (section, cleaned title). section is 'new' | 'improved' | 'fixed' | None (internal)."""
    labels = {lb.lower() for lb in change.labels}
    title = change.title.strip()
    emoji_section = "unset"
    for emo, sect in _GITMOJI.items():
        if title.startswith(emo):
            emoji_section = sect
            title = title[len(emo):].lstrip("\ufe0f ").strip()
            break
    ctype = None
    m = _CC.match(title)
    if m:
        ctype, title = m.group(1).lower(), m.group(3)
    title = re.sub(r"\s*\(#\d+\)$", "", title).strip()
    title = title[:1].upper() + title[1:]

    if change.author.lower() in _DEP_BOTS or ctype in _SKIP_TYPES or _NOISE.match(title):
        return None, title
    if ctype == "deps" or (m and "deps" in (m.group(2) or "")):
        return None, title
    if _internal_only(change):
        return None, title
    if emoji_section != "unset":
        return emoji_section, title
    if ctype == "feat" or labels & {"feature", "enhancement", "new feature", "type: feature"}:
        return "new", title
    if ctype == "fix" or labels & {"bug", "bugfix", "fix", "type: bug"}:
        return "fixed", title
    if ctype == "docs" or (change.files and all(_DOCS.search(f.path) for f in change.files)):
        return "improved", title
    if _FIX_WORDS.search(change.title):
        return "fixed", title
    if _NEW_WORDS.search(title):
        return "new", title
    return "improved", title


# ---------- plain-language rewrite of a cleaned title (fallback notes, and model answers that copy titles) ----

_PAST = {
    "add": "Added", "introduce": "Introduced", "implement": "Implemented", "enable": "Enabled",
    "include": "Included", "allow": "Allowed", "improve": "Improved", "update": "Updated", "make": "Made",
    "document": "Documented", "collapse": "Collapsed", "cap": "Capped", "remove": "Removed",
    "rename": "Renamed", "fix": "Fixed", "resolve": "Resolved", "handle": "Handled", "prevent": "Prevented",
    "avoid": "Avoided", "reduce": "Reduced", "increase": "Increased", "upgrade": "Upgraded", "move": "Moved",
    "replace": "Replaced", "simplify": "Simplified", "clarify": "Clarified", "polish": "Polished",
    "tweak": "Tweaked", "change": "Changed", "drop": "Dropped", "deprecate": "Deprecated", "hide": "Hid",
    "show": "Showed", "display": "Displayed", "cache": "Cached", "limit": "Limited", "restore": "Restored",
    "create": "Created", "export": "Exported", "rewrite": "Rewrote", "write": "Wrote", "build": "Built",
    "set": "Set", "keep": "Kept", "return": "Returned", "group": "Grouped", "sort": "Sorted", "skip": "Skipped",
    "warn": "Warned", "respect": "Respected", "accept": "Accepted", "expose": "Exposed", "rework": "Reworked",
    "refine": "Refined", "optimize": "Optimized", "translate": "Translated", "migrate": "Migrated",
    "switch": "Switched", "convert": "Converted", "extend": "Extended", "redesign": "Redesigned",
    "speed": "Sped", "clean": "Cleaned", "let": "Let", "stop": "Stopped", "retry": "Retried",
}
_INTERNAL_CLAUSE = re.compile(
    r"\b(lint\w*|typos?|tests?|pytest|ci|check errors?|refactor\w*|formatting|ruff|mypy|eslint|prettier|pre-commit)\b",
    re.I,
)


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s and (len(s) == 1 or not s[1].isupper()) else s


def _past(clause: str, section: str | None, ctype: str | None) -> str:
    m = re.match(r"^default\s+(.+?)\s+to\s+(.+)$", clause, re.I)
    if m:
        return f"{m.group(1)[:1].upper()}{m.group(1)[1:]} now defaults to {m.group(2)}"
    m = re.match(r"^support\s+(.+)$", clause, re.I)
    if m:
        return f"Added support for {m.group(1)}"
    first, _, rest = clause.partition(" ")
    w = first.lower()
    base = w if w in _PAST else (w[:-2] if w.endswith("es") and w[:-2] in _PAST else
                                 (w[:-1] if w.endswith("s") and w[:-1] in _PAST else None))
    if base:
        return (_PAST[base] + " " + rest).strip()
    if section == "fixed" and not w.startswith("fix"):
        return "Fixed " + _lower_first(clause)
    if section == "new" and ctype == "feat":
        return "Added " + _lower_first(clause)
    return clause


def plain(title: str, section: str | None = None, ctype: str | None = None) -> str:
    """Rewrite a commit-style title as a short past-tense line for users, without inventing anything.

    "Collapse repeated notes; make .env safe" -> "Collapsed repeated notes and made .env safe".
    Clauses about tests, linting or CI are dropped when another clause is left.
    """
    clauses = [c.strip() for c in re.split(r";\s+", title) if c.strip()]
    if not clauses:
        return title
    kept = [c for c in clauses if not _INTERNAL_CLAUSE.search(c)] or clauses[:1]
    parts = [_past(c, section, ctype) if i == 0 else _lower_first(_past(c, None, None))
             for i, c in enumerate(kept)]
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + (", and " if len(parts) > 2 else " and ") + parts[-1]


def _ctype(change: Change) -> str | None:
    title = change.title.strip()
    for emo in _GITMOJI:
        if title.startswith(emo):
            title = title[len(emo):].lstrip("\ufe0f ").strip()
            break
    m = _CC.match(title)
    return m.group(1).lower() if m else None


_GROUP_KEY = re.compile(r"^(.{6,}?)\s+(?:for|in|of)\s+\S", re.I)
GROUP_MIN = 3


def heuristic_notes(changes: list[Change]) -> dict[str, list[str]]:
    """Fallback notes. Runs of near-identical titles ("Update translations for X") collapse into one line."""
    grouped: dict[str, list[tuple[str, str, str]]] = {"new": [], "improved": [], "fixed": []}
    for c in changes:
        section, title = classify(c)
        if section:
            m = _GROUP_KEY.match(title)
            grouped[section].append((m.group(1) if m else title, plain(title, section, _ctype(c)), c.ref))
    out: dict[str, list[str]] = {}
    for section, items in grouped.items():
        counts: dict[str, int] = {}
        for key, _, _ in items:
            counts[key] = counts.get(key, 0) + 1
        lines, done = [], set()
        for key, title, ref in items:
            if counts[key] >= GROUP_MIN:
                if key in done:
                    continue
                refs = [r for k, _, r in items if k == key]
                shown = ", ".join(refs[:4]) + (", ..." if len(refs) > 4 else "")
                lines.append(f"{plain(key, section)} ({len(refs)} changes: {shown})")
                done.add(key)
            else:
                lines.append(f"{title} ({ref})")
        out[section] = lines
    return out
