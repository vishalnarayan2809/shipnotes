from datetime import datetime, timezone

from shipnotes.github import is_merge_or_pr_commit, merged_in_window, parse_files, parse_pull

PR = {
    "number": 42, "title": " feat: dark mode ", "html_url": "https://github.com/o/r/pull/42",
    "user": {"login": "alice"}, "body": "x" * 2000,
    "labels": [{"name": "enhancement"}], "merged_at": "2026-12-18T10:00:00Z",
}


def test_parse_pull():
    c = parse_pull(PR)
    assert (c.kind, c.ref, c.title, c.author, c.labels) == ("pr", "#42", "feat: dark mode", "alice", ["enhancement"])
    assert len(c.body) == 600


def test_parse_pull_handles_nulls():
    c = parse_pull({"number": 1, "title": None, "user": None, "body": None, "labels": None})
    assert c.title == "" and c.author == "" and c.body == "" and c.labels == []


def test_parse_files():
    fs = parse_files([{"filename": "a.py", "additions": 3, "deletions": None, "status": "added"}])
    assert fs[0].path == "a.py" and fs[0].additions == 3 and fs[0].deletions == 0 and fs[0].status == "added"


def test_merged_in_window_filters_and_sorts():
    since = datetime(2026, 12, 12, tzinfo=timezone.utc)
    pulls = [
        {"number": 1, "merged_at": "2026-12-13T00:00:00Z"},
        {"number": 2, "merged_at": None},  # closed, not merged
        {"number": 3, "merged_at": "2026-12-01T00:00:00Z"},  # too old
        {"number": 4, "merged_at": "2026-12-18T00:00:00Z"},
    ]
    assert [p["number"] for p in merged_in_window(pulls, since)] == [4, 1]


def test_merge_commit_detection():
    titles = {"Add thing"}
    mk = lambda msg, parents=1: {"commit": {"message": msg}, "parents": [{}] * parents}
    assert is_merge_or_pr_commit(mk("Merge pull request #5 from x/y"), titles)
    assert is_merge_or_pr_commit(mk("whatever", parents=2), titles)
    assert is_merge_or_pr_commit(mk("Fix crash (#77)\n\nbody"), titles)
    assert is_merge_or_pr_commit(mk("Add thing"), titles)
    assert not is_merge_or_pr_commit(mk("Hotfix typo in README"), titles)
