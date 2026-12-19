"""Dev harness: replay a local git clone through Shipnotes' heuristics + renderer (no GitHub API, no model).

Usage: python scripts/replay_git.py /path/to/clone owner/name DAYS [--anchor-head]
Squash-merge commits titled "Title (#123)" become PR changes; others become commits.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from shipnotes.models import Change, FileChange, Report  # noqa: E402
from shipnotes.risk import find_risks, heuristic_notes  # noqa: E402
from shipnotes.service import render  # noqa: E402


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def load(repo: str, slug: str, days: int, anchor_head: bool) -> list[Change]:
    end = datetime.fromisoformat(git(repo, "log", "-1", "--format=%cI").strip()) if anchor_head else datetime.now().astimezone()
    since = (end - timedelta(days=days)).isoformat()
    out = git(repo, "log", "--first-parent", f"--since={since}", "--format=@@%H%x09%an%x09%s", "--numstat")
    changes: list[Change] = []
    for block in out.split("@@")[1:]:
        head, *rest = block.strip("\n").split("\n")
        sha, author, subject = head.split("\t", 2)
        m = re.search(r"\(#(\d+)\)\s*$", subject)
        files = []
        for line in rest:
            parts = line.split("\t")
            if len(parts) == 3:
                a, d, p = parts
                files.append(FileChange(p, int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0))
        if m:
            changes.append(Change("pr", f"#{m.group(1)}", subject[: m.start()].strip(),
                                  f"https://github.com/{slug}/pull/{m.group(1)}", author=author, files=files))
        else:
            changes.append(Change("commit", sha[:7], subject, f"https://github.com/{slug}/commit/{sha}",
                                  author=author, files=files))
    return changes


if __name__ == "__main__":
    path, slug, days = sys.argv[1], sys.argv[2], int(sys.argv[3])
    t0 = time.monotonic()
    changes = load(path, slug, days, "--anchor-head" in sys.argv)
    t1 = time.monotonic()
    risks = find_risks(changes)
    notes = heuristic_notes(changes)
    t2 = time.monotonic()
    rep = Report(repo=slug, days=days, change_count=len(changes), used_llm=False, risks=risks,
                 timings={"total": t2 - t0}, **notes)
    print(render(rep))
    print(f"\n[git read {t1 - t0:.2f}s | heuristics {1000 * (t2 - t1):.1f} ms | {len(changes)} changes]", file=sys.stderr)
