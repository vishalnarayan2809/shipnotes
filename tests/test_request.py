import pytest

from shipnotes.request import parse_request


@pytest.mark.parametrize("text,repo,days", [
    ("What shipped in fastapi/fastapi in the last 7 days?", "fastapi/fastapi", 7),
    ("vercel/next.js past 2 weeks", "vercel/next.js", 14),
    ("https://github.com/pallets/flask last month", "pallets/flask", 30),
    ("https://github.com/pallets/flask.git", "pallets/flask", 7),
    ("notes for owner/repo-name, 3 days please", "owner/repo-name", 3),
    ("repo: a-b/c_d.e last week", "a-b/c_d.e", 7),
    ("hello", None, 7),
    ("give me 2/3 of the notes", None, 7),
])
def test_parse(text, repo, days):
    r = parse_request(text)
    assert r.repo == repo
    assert r.days == days


def test_clamps_window():
    r = parse_request("foo/bar last 400 days")
    assert r.days == 31 and r.clamped
