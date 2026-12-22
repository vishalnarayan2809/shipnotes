"""Writes tests/js/fixtures.json: inputs plus the Python code's answers, for the JS parity test.

Run from the repo root after changing shipnotes/risk.py or shipnotes/request.py:
    PYTHONPATH=. python tests/js/make_fixtures.py && node --test tests/js/parity.test.mjs
"""
from __future__ import annotations

import json

from shipnotes.models import Change, FileChange, Report
from shipnotes.request import parse_request
from shipnotes.risk import assess, classify, find_risks, heuristic_notes, plain
from shipnotes.service import render

REQUESTS = [
    "What shipped in fastapi/fastapi in the last 7 days?", "vercel/next.js past 2 weeks",
    "https://github.com/pallets/flask last month", "https://github.com/pallets/flask.git",
    "notes for owner/repo-name, 3 days please", "repo: a-b/c_d.e last week", "hello",
    "give me 2/3 of the notes", "foo/bar last 400 days", "foo/bar last 0 days", "and/or x/y",
    "torvalds/linux past fortnight", "o/r last day", "o/r 5w", "o/r 2 months", "  ", "1/2 3/4 a/b",
    "Check github.com/octo-org/octo.repo, last 10 days", "x/y.git, please", "what about me/proj!",
]

PLAIN = [
    ("Add CSV export", "new", None), ("Support Groq as an LLM provider alongside Nebius", "new", None),
    ("Default Groq model to gpt-oss-120b with low reasoning effort; clean check errors", "improved", None),
    ("Collapse repeated fallback notes; make .env.example safe to source", "improved", None),
    ("Speed up search", "improved", None), ("Crash when saving an empty draft", "fixed", None),
    ("Dark mode", "new", "feat"), ("Fixes API timeout", "fixed", None), ("API timeouts on login", "fixed", None),
    ("Make search faster", "improved", None), ("Shipnotes v1: chat agent", "improved", None),
    ("Add a; fix lint; update docs; remove b", "new", None), ("Add tests; fix lint", "improved", None),
    ("a", "new", "feat"), ("Updates deps", None, None), ("Resolves #12", "fixed", None), ("", "new", None),
    ("Use X; switches Y to Z", "improved", None), ("Default to dark theme", "improved", None),
]

# (title, files, author, labels, body)
CASES = [
    ("Update stuff", [("db/migrations/0042_add_col.py", 20, 0)], "alice", [], ""),
    ("Update stuff", [("prisma/schema.prisma", 2, 1)], "alice", [], ""),
    ("Update stuff", [("sql/seed.sql", 2, 1), ("migrations/2.sql", 1, 0), ("alembic/v/3.py", 1, 0)], "alice", [], ""),
    ("Update stuff", [("package.json", 1, 1), ("package-lock.json", 50, 40)], "alice", [], ""),
    ("Bump x from 1 to 2", [], "dependabot[bot]", [], ""),
    ("Update stuff", [("src/auth/session.ts", 5, 5)], "alice", [], ""),
    ("Update stuff", [("lib/oauth_client.py", 5, 5)], "alice", [], ""),
    ("Update stuff", [(".github/workflows/release.yml", 3, 1)], "alice", [], ""),
    ("Update stuff", [("src/author_list.py", 5, 5)], "alice", [], ""),
    ("feat(api)!: drop v1 endpoints", [], "alice", [], ""),
    ("Update stuff", [], "alice", [], "BREAKING CHANGE: renamed option"),
    ("Update stuff", [], "alice", ["breaking-change"], ""),
    ("Update stuff", [("api/openapi.yaml", 2, 40)], "alice", [], ""),
    ("Update stuff", [("schema.graphql", 40, 2)], "alice", [], ""),
    ("Update stuff", [("src/engine.py", 450, 100)], "alice", [], ""),
    ("Update stuff", [("src/engine.py", 450, 100), ("tests/test_engine.py", 30, 0)], "alice", [], ""),
    ("Update stuff", [("docs/guide.md", 900, 0), ("yarn.lock", 3000, 0)], "alice", [], ""),
    ("Update stuff", [("src/button.tsx", 10, 2)], "alice", [], ""),
    ("release: v8.4.4", [("package.json", 1, 1)], "alice", [], ""),
    ("chore: bump eslint", [("package.json", 1, 1)], "alice", [], ""),
    ("Update stuff", [("requirements-dev.txt", 1, 1)], "alice", [], ""),
    ("Drop support for Python 3.10", [], "alice", [], ""),
    ("Rename the --out flag to --output", [], "alice", [], ""),
    ("Remove unused helper", [], "alice", [], ""),
    ("feat: dark mode (#12)", [], "alice", [], ""),
    ("fix(ui): crash on save", [], "alice", [], ""),
    ("Add CSV export", [], "alice", [], ""),
    ("Speed up search", [], "alice", ["bug"], ""),
    ("chore: tidy", [], "alice", [], ""),
    ("Make search faster", [], "alice", [], ""),
    ("✨ Include Pydantic skills (#16968)", [], "alice", [], ""),
    ("🐛 Fix Depends with annotations", [], "alice", [], ""),
    ("🔖 Release version 0.168.3", [], "alice", [], ""),
    ("📝 Update release notes", [], "alice", [], ""),
    ("release: create-vite@9.4.1", [], "alice", [], ""),
    ("fix(deps): update all non-major dependencies", [], "renovate[bot]", [], ""),
    ("fix(deps): update all non-major dependencies", [], "alice", [], ""),
    ("⬆️ Bump ruff from 0.1 to 0.2", [("requirements-tests.txt", 1, 1)], "dependabot[bot]", [], ""),
    ("♻️ Refactor routing", [("fastapi/routing.py", 300, 200)], "alice", [], ""),
    ("docs: explain tokens", [("docs/en/tokens.md", 20, 1)], "alice", [], ""),
    ("Tweak README", [("README.md", 2, 1), ("docs/x.rst", 1, 1)], "alice", [], ""),
    ("Resolve race in worker", [("src/worker.go", 10, 3), ("src/worker_test.go", 5, 0)], "alice", [], ""),
    ("Enable caching", [("Dockerfile", 2, 1), ("src/Session/store.rb", 1, 1)], "alice", ["security"], ""),
    ("Improve logout flow", [("app/controllers/LogoutController.php", 2, 1)], "alice", [], ""),
    ("feat(Deps): new thing", [], "alice", [], ""),
    ("Update translations for fr", [], "alice", [], ""),
    ("Merge branch 'main' into dev", [], "alice", [], ""),
    ("1.2.3", [], "alice", [], ""),
    ("Bump version to 2.0", [], "alice", [], ""),
    ("perf: faster startup", [("src/a.ts", 1, 1)], "alice", ["enhancement"], ""),
    ("Patch typo", [], "alice", [], ""),
    ("refactor!: remove legacy API", [("proto/svc.proto", 0, 10, "removed")], "alice", [], ""),
    ("🌐 Update translations for de (update-outdated)", [], "alice", [], ""),
    ("Add shipping checklist", [("CHECKLIST.md", 29, 0)], "alice", [], ""),
    ("Make pytest find the package", [("pytest.ini", 2, 0), ("README.md", 1, 1)], "alice", [], ""),
    ("Document setup", [("README.md", 4, 1)], "alice", [], ""),
    ("Add export", [("src/export.py", 40, 0), ("tests/test_export.py", 9, 0)], "alice", [], ""),
    ("Default Groq model to gpt-oss-120b; clean check errors", [("shipnotes/llm.py", 5, 2)], "alice", [], ""),
    ("deleted the deprecated endpoint", [("e2e/flow.spec.ts", 1, 1), ("src/big.ts", 500, 0)], "alice", [], ""),
]


def mk(i, case):
    title, files, author, labels, body = case
    fs = [FileChange(*f) for f in files]
    return Change(kind="pr", ref=f"#{i}", title=title, url=f"u{i}", author=author, body=body,
                  labels=list(labels), files=fs)


def as_dict(c: Change):
    return {"kind": c.kind, "ref": c.ref, "title": c.title, "url": c.url, "author": c.author,
            "body": c.body, "labels": c.labels,
            "files": [{"path": f.path, "additions": f.additions, "deletions": f.deletions, "status": f.status}
                      for f in c.files]}


def main():
    changes = [mk(i, c) for i, c in enumerate(CASES)]
    translations = [mk(100 + i, (f"🌐 Update translations for {l} (update-outdated)", [], "a", [], ""))
                    for i, l in enumerate(("fr", "de", "es", "ja", "ko", "zh"))]
    groups = [changes, translations + changes[:5], []]
    out = {
        "requests": [{"text": t, **parse_request(t).__dict__} for t in REQUESTS],
        "changes": [{"change": as_dict(c), "assess": assess(c), "classify": list(classify(c))} for c in changes],
        "groups": [],
        "plain": [{"args": list(a), "out": plain(*a)} for a in PLAIN],
    }
    for g in groups:
        sections = heuristic_notes(g)
        risks = find_risks(g)
        rep = Report(repo="o/r", days=7, change_count=len(g), used_llm=False, new=sections["new"],
                     improved=sections["improved"], fixed=sections["fixed"], risks=risks,
                     notes=["a caveat"], timings={"total": 0.0})
        out["groups"].append({"changes": [as_dict(c) for c in g], "notes": sections,
                              "risks": [r.__dict__ for r in risks], "markdown": render(rep)})
    with open("tests/js/fixtures.json", "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
