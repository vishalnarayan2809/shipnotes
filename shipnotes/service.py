"""Orchestrates one job: parse -> fetch -> heuristics -> model (with deadline) -> markdown."""
from __future__ import annotations

import asyncio
import logging
import re
import time

from . import llm
from .github import GitHubError, fetch_changes
from .models import Change, Report, Risk
from .request import MAX_DAYS, parse_request
from .risk import _ctype, classify, find_risks, heuristic_notes, plain

log = logging.getLogger("shipnotes")

TOTAL_BUDGET = 17.0  # seconds; leaves headroom under the 20 s target for agent messaging
GITHUB_TIMEOUT = 6.0  # per request
GITHUB_BUDGET = 11.0  # whole fetch phase
MIN_LLM_TIME = 3.0
CACHE_TTL = 600.0
MAX_RISKS_SHOWN = 8

_cache: dict[tuple[str, int], tuple[float, Report]] = {}
_inflight: dict[tuple[str, int], asyncio.Future] = {}

HELP = (
    "Hi! I'm **Shipnotes**. Give me a public GitHub repo and (optionally) a time window, and I'll write "
    "user-facing release notes plus a short list of risky changes for reviewers.\n\n"
    "Try: `What shipped in fastapi/fastapi in the last 7 days?`\n\n"
    f"Windows: `last 3 days`, `past 2 weeks`, `last month` (default 7 days, max {MAX_DAYS})."
)


def merge_risks(heur: list[Risk], model_risks: list[dict], changes: list[Change]) -> list[Risk]:
    by_ref = {c.ref: c for c in changes}
    merged = list(heur)
    seen = {r.ref for r in heur}
    for mr in model_risks:
        ref = mr["ref"] if mr["ref"] in by_ref else f"#{mr['ref'].lstrip('#')}"
        if ref in seen or ref not in by_ref:  # ignore refs the model made up
            continue
        c = by_ref[ref]
        merged.append(Risk(ref=ref, title=c.title, url=c.url, reasons=[mr["reason"]]))
        seen.add(ref)
    return merged


_REFS = re.compile(r"\s*\(([^()]*)\)\s*$")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def unparrot(sections: dict[str, list[str]], changes: list[Change]) -> dict[str, list[str]]:
    """Rewrite model lines that just repeat a commit/PR title, so users never get raw titles."""
    by_title: dict[str, Change] = {}
    for c in changes:
        by_title[_norm(c.title)] = c
        by_title[_norm(classify(c)[1])] = c
    out = {}
    for key, items in sections.items():
        fixed = []
        for item in items:
            m = _REFS.search(item)
            text = item[: m.start()] if m else item
            c = by_title.get(_norm(text))
            if c is not None:
                text = plain(classify(c)[1], key, _ctype(c))
                item = text + (item[m.start():] if m else f" ({c.ref})")
            fixed.append(item)
        out[key] = fixed
    return out


async def build_report(repo: str, days: int) -> Report:
    t0 = time.monotonic()
    try:
        changes, caveats = await asyncio.wait_for(
            fetch_changes(repo, days, timeout=GITHUB_TIMEOUT), GITHUB_BUDGET)
    except asyncio.TimeoutError as e:
        raise GitHubError("GitHub is responding slowly right now. Please try again in a minute.") from e
    t_fetch = time.monotonic() - t0

    heur_risks = find_risks(changes)
    sections = heuristic_notes(changes)
    risks = heur_risks
    used_llm = False
    t_llm = 0.0
    if changes and llm.configured():
        remaining = TOTAL_BUDGET - (time.monotonic() - t0)
        if remaining >= MIN_LLM_TIME:
            t1 = time.monotonic()
            try:
                out = await asyncio.wait_for(
                    llm.write_notes(changes, heur_risks, repo, days, timeout=remaining), remaining
                )
                if out["new"] or out["improved"] or out["fixed"] or not any(sections.values()):
                    sections = unparrot({k: out[k] for k in ("new", "improved", "fixed")}, changes)
                    used_llm = True
                risks = merge_risks(heur_risks, out["risks"], changes)
            except (llm.LLMError, asyncio.TimeoutError) as e:
                log.warning("model step failed, using heuristics: %s", e)
                caveats.append("The writing model was slow or unavailable, so these notes come from PR titles.")
            t_llm = time.monotonic() - t1
        else:
            caveats.append("GitHub was slow, so these notes come straight from PR titles.")

    return Report(
        repo=repo, days=days, change_count=len(changes), used_llm=used_llm,
        new=sections["new"], improved=sections["improved"], fixed=sections["fixed"],
        risks=risks, notes=caveats,
        timings={"github": round(t_fetch, 2), "model": round(t_llm, 2),
                 "total": round(time.monotonic() - t0, 2)},
    )


async def get_report(repo: str, days: int) -> Report:
    """Cached + de-duplicated (two people asking at once share one job)."""
    key = (repo.lower(), days)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1]
    if key in _inflight:
        return await asyncio.shield(_inflight[key])
    fut = asyncio.ensure_future(build_report(repo, days))
    _inflight[key] = fut
    try:
        report = await fut
        _cache[key] = (time.monotonic(), report)
        return report
    finally:
        _inflight.pop(key, None)


def render(report: Report) -> str:
    r = report
    lines = [f"## Release notes: `{r.repo}` (last {r.days} day{'s' if r.days != 1 else ''})", ""]
    if r.change_count == 0:
        lines.append("Nothing was merged or committed to the default branch in this window.")
    else:
        any_notes = False
        for key, heading in (("new", "New"), ("improved", "Improved"), ("fixed", "Fixed")):
            items = getattr(r, key)
            if items:
                any_notes = True
                lines.append(f"### {heading}")
                lines += [f"- {i}" for i in items]
                lines.append("")
        if not any_notes:
            lines.append("No user-facing changes: everything merged was internal (CI, deps, refactors).")
            lines.append("")

        lines.append("## Risky changes (for reviewers)")
        if r.risks:
            for k in r.risks[:MAX_RISKS_SHOWN]:
                lines.append(f"- [{k.ref}]({k.url}) {k.title}: {'; '.join(k.reasons)}")
            if len(r.risks) > MAX_RISKS_SHOWN:
                lines.append(f"- ...and {len(r.risks) - MAX_RISKS_SHOWN} more")
        else:
            lines.append("- Nothing flagged (no migrations, dependency bumps, auth files or big untested diffs).")
    lines.append("")
    src = f"written by `{llm.model_name()}` on {llm.provider_label()}" if r.used_llm else "grouped from PR titles"
    lines.append(f"_{r.change_count} changes scanned, {src}, {r.timings.get('total', 0):.1f}s._")
    for n in r.notes:
        lines.append(f"_Note: {n}_")
    return "\n".join(lines).strip()


async def answer(text: str) -> str:
    """The whole agent behaviour: free text in, markdown out. Never raises."""
    req = parse_request(text)
    if not req.repo:
        return HELP
    try:
        report = await get_report(req.repo, req.days)
    except GitHubError as e:
        return f"{e}\n\nUse the `owner/name` form, e.g. `fastapi/fastapi`."
    except Exception:  # noqa: BLE001 - a chat agent should always reply
        log.exception("job failed")
        return "Sorry, something went wrong on my side while reading that repo. Please try again."
    out = render(report)
    if req.clamped:
        out += f"\n_Note: I capped the window at {MAX_DAYS} days to stay fast._"
    return out
