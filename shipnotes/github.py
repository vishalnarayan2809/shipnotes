"""Fetch merged PRs and direct commits for a repo/time window from the public GitHub REST API.

Kept deliberately small: a handful of requests, run concurrently, capped so a job
fits comfortably inside the 20-second budget.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import httpx

from .models import Change, FileChange

API = "https://api.github.com"
MAX_PRS = 25  # PRs whose files we fetch
MAX_COMMITS = 10  # direct commits (no PR) whose files we fetch
MAX_FILES = 100  # per PR/commit, one page
BODY_CHARS = 600


class GitHubError(Exception):
    """User-facing error (repo missing, rate limited, ...)."""


def _headers() -> dict[str, str]:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "shipnotes-agent",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _raise_for(resp: httpx.Response, repo: str) -> None:
    if resp.status_code == 404:
        raise GitHubError(f"I couldn't find a public repo called `{repo}`.")
    if resp.status_code in (403, 429) and (
        resp.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in resp.text.lower()
    ):
        raise GitHubError("GitHub's API rate limit is used up for now. Please try again in a few minutes.")
    if resp.status_code >= 400:
        raise GitHubError(f"GitHub returned an error ({resp.status_code}) for `{repo}`.")


def _parse_time(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse_pull(p: dict) -> Change:
    return Change(
        kind="pr",
        ref=f"#{p['number']}",
        title=(p.get("title") or "").strip(),
        url=p.get("html_url", ""),
        author=(p.get("user") or {}).get("login", ""),
        body=(p.get("body") or "")[:BODY_CHARS],
        labels=[lb.get("name", "") for lb in p.get("labels") or []],
    )


def parse_files(files: list[dict]) -> list[FileChange]:
    return [
        FileChange(
            path=f.get("filename", ""),
            additions=int(f.get("additions") or 0),
            deletions=int(f.get("deletions") or 0),
            status=f.get("status", "modified"),
        )
        for f in files
    ]


def merged_in_window(pulls: list[dict], since: datetime) -> list[dict]:
    out = []
    for p in pulls:
        merged = _parse_time(p.get("merged_at"))
        if merged and merged >= since:
            out.append(p)
    out.sort(key=lambda p: p["merged_at"], reverse=True)
    return out


def is_merge_or_pr_commit(c: dict, pr_titles: set[str]) -> bool:
    msg = ((c.get("commit") or {}).get("message") or "").strip()
    first = msg.splitlines()[0] if msg else ""
    if len(c.get("parents") or []) > 1:
        return True
    if first.startswith("Merge pull request") or first.startswith("Merge branch"):
        return True
    # squash merges: "Title (#123)"
    if first.rstrip().endswith(")") and "(#" in first:
        return True
    return first in pr_titles


async def _get(client: httpx.AsyncClient, url: str, repo: str, **params) -> httpx.Response:
    resp = await client.get(url, params=params or None)
    _raise_for(resp, repo)
    return resp


async def fetch_changes(repo: str, days: int, timeout: float = 8.0) -> tuple[list[Change], list[str]]:
    """Return (changes, caveats). Raises GitHubError for user-facing failures."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    caveats: list[str] = []
    async with httpx.AsyncClient(base_url=API, headers=_headers(), timeout=timeout) as client:
        try:
            # Recently-updated closed PRs, plus commits on the default branch, in parallel.
            pulls_r, commits_r = await asyncio.gather(
                _get(client, f"/repos/{repo}/pulls", repo, state="closed", sort="updated",
                     direction="desc", per_page=100),
                _get(client, f"/repos/{repo}/commits", repo, since=since.isoformat(), per_page=100),
            )
        except httpx.HTTPError as e:
            raise GitHubError(f"Couldn't reach GitHub ({type(e).__name__}). Please try again.") from e

        merged = merged_in_window(pulls_r.json(), since)
        if len(merged) > MAX_PRS:
            caveats.append(f"{len(merged)} PRs merged in this window; I looked at the latest {MAX_PRS}.")
        merged = merged[:MAX_PRS]
        changes = [parse_pull(p) for p in merged]

        titles = {c.title for c in changes}
        direct = [c for c in commits_r.json() if not is_merge_or_pr_commit(c, titles)]
        if not merged:  # repos that don't use PRs: commits are the changelog
            direct_cap = MAX_COMMITS
        else:
            direct_cap = min(5, MAX_COMMITS)
        direct = direct[:direct_cap]
        # Commit-list entries have no file info; their files come from per-commit calls below.
        commit_changes = []
        for c in direct:
            msg = (c.get("commit") or {}).get("message") or ""
            first, _, rest = msg.partition("\n")
            commit_changes.append(Change(
                kind="commit",
                ref=c["sha"][:7],
                title=first.strip(),
                url=c.get("html_url", ""),
                author=(c.get("author") or {}).get("login", "")
                or ((c.get("commit") or {}).get("author") or {}).get("name", ""),
                body=rest.strip()[:BODY_CHARS],
            ))

        async def pr_files(ch: Change, number: str):
            try:
                r = await _get(client, f"/repos/{repo}/pulls/{number}/files", repo, per_page=MAX_FILES)
                data = r.json()
                ch.files = parse_files(data)
                ch.files_truncated = len(data) >= MAX_FILES
            except (GitHubError, httpx.HTTPError):
                ch.files_truncated = True

        async def commit_files(ch: Change, sha: str):
            try:
                r = await _get(client, f"/repos/{repo}/commits/{sha}", repo)
                data = r.json().get("files") or []
                ch.files = parse_files(data[:MAX_FILES])
                ch.files_truncated = len(data) >= MAX_FILES
            except (GitHubError, httpx.HTTPError):
                ch.files_truncated = True

        tasks = [pr_files(ch, ch.ref.lstrip("#")) for ch in changes]
        tasks += [commit_files(ch, c["sha"]) for ch, c in zip(commit_changes, direct)]
        await asyncio.gather(*tasks)

    if any(c.files_truncated for c in changes + commit_changes):
        caveats.append("File lists for some changes were incomplete, so the risk check may miss something.")
    return changes + commit_changes, caveats
