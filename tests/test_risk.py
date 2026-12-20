from shipnotes.models import Change, FileChange
from shipnotes.risk import assess, classify, find_risks, heuristic_notes


def ch(title="Update stuff", files=(), author="alice", labels=(), body="", ref="#1"):
    return Change(kind="pr", ref=ref, title=title, url="u", author=author, body=body,
                  labels=list(labels), files=[FileChange(*f) for f in files])


def has(reasons, word):
    return any(word in r for r in reasons)


def test_migration():
    assert has(assess(ch(files=[("db/migrations/0042_add_col.py", 20, 0)])), "migration")
    assert has(assess(ch(files=[("prisma/schema.prisma", 2, 1)])), "migration")
    assert has(assess(ch(files=[("sql/seed.sql", 2, 1)])), "migration")


def test_dependency_bump():
    r = assess(ch(files=[("package.json", 1, 1), ("package-lock.json", 50, 40)]))
    assert has(r, "dependency") and "package.json" in r[0]
    assert has(assess(ch(author="dependabot[bot]", title="Bump x from 1 to 2")), "dependency")


def test_auth_and_ci():
    assert has(assess(ch(files=[("src/auth/session.ts", 5, 5)])), "auth/security")
    assert has(assess(ch(files=[("lib/oauth_client.py", 5, 5)])), "auth/security")
    assert has(assess(ch(files=[(".github/workflows/release.yml", 3, 1)])), "CI")
    # "author.py" must not look like auth code
    assert not has(assess(ch(files=[("src/author_list.py", 5, 5)])), "auth/security")


def test_breaking():
    assert has(assess(ch(title="feat(api)!: drop v1 endpoints")), "breaking")
    assert has(assess(ch(body="BREAKING CHANGE: renamed option")), "breaking")
    assert has(assess(ch(labels=["breaking-change"])), "breaking")
    assert has(assess(ch(files=[("api/openapi.yaml", 2, 40)])), "removes from API")


def test_large_diff_without_tests():
    big = [("src/engine.py", 450, 100)]
    assert has(assess(ch(files=big)), "no test")
    assert not has(assess(ch(files=big + [("tests/test_engine.py", 30, 0)])), "no test")
    # docs and lockfiles don't count toward size
    assert not has(assess(ch(files=[("docs/guide.md", 900, 0), ("yarn.lock", 3000, 0)])), "no test")


def test_safe_change_has_no_risks():
    assert assess(ch(files=[("src/button.tsx", 10, 2)])) == []


def test_find_risks_orders_by_reason_count():
    a = ch(ref="#1", files=[("src/auth/x.py", 1, 1)])
    b = ch(ref="#2", files=[("migrations/1.py", 1, 1), ("requirements.txt", 1, 1)])
    c = ch(ref="#3", files=[("src/ui.py", 1, 1)])
    assert [r.ref for r in find_risks([a, b, c])] == ["#2", "#1"]


def test_classify():
    assert classify(ch(title="feat: dark mode (#12)")) == ("new", "Dark mode")
    assert classify(ch(title="fix(ui): crash on save"))[0] == "fixed"
    assert classify(ch(title="Add CSV export"))[0] == "new"
    assert classify(ch(title="Speed up search", labels=["bug"]))[0] == "fixed"
    assert classify(ch(title="chore: tidy"))[0] is None
    assert classify(ch(title="Bump x", author="dependabot[bot]"))[0] is None
    assert classify(ch(title="Make search faster"))[0] == "improved"


def test_heuristic_notes():
    out = heuristic_notes([ch(title="feat: a", ref="#1"), ch(title="fix: b", ref="#2"), ch(title="ci: c", ref="#3")])
    assert out == {"new": ["Added a (#1)"], "improved": [], "fixed": ["Fixed b (#2)"]}


def test_security_word_matching():
    from shipnotes.risk import _is_security_path as sec
    assert sec("src/authMiddleware.ts") and sec("app/Sessions/store.rb") and sec("utils/passwords.py")
    assert not sec("src/AuthorCard.tsx") and not sec("docs/tokenizer.md") and not sec("lib/oauthor.py")


def test_version_only_manifest_is_not_a_dep_change():
    assert not has(assess(ch(title="release: v8.4.4", files=[("package.json", 1, 1)])), "dependency")
    assert has(assess(ch(title="chore: bump eslint", files=[("package.json", 1, 1)])), "dependency")
    assert has(assess(ch(files=[("requirements-dev.txt", 1, 1)])), "dependency")


def test_possibly_breaking():
    assert has(assess(ch(title="Drop support for Python 3.10")), "possibly breaking")
    assert has(assess(ch(title="Rename the --out flag to --output")), "possibly breaking")
    assert not has(assess(ch(title="Remove unused helper")), "breaking")


def test_gitmoji_and_noise():
    assert classify(ch(title="✨ Include Pydantic skills (#16968)")) == ("new", "Include Pydantic skills")
    assert classify(ch(title="🐛 Fix Depends with annotations"))[0] == "fixed"
    assert classify(ch(title="🔖 Release version 0.168.3"))[0] is None
    assert classify(ch(title="📝 Update release notes"))[0] is None
    assert classify(ch(title="release: v8.4.4"))[0] is None
    assert classify(ch(title="release: create-vite@9.4.1"))[0] is None
    assert classify(ch(title="fix(deps): update all non-major dependencies"))[0] is None


def test_heuristic_notes_collapses_repeats():
    titles = [f"🌐 Update translations for {l} (update-outdated)" for l in ("fr", "de", "es", "ja")]
    cs = [ch(title=t, ref=f"#{i}") for i, t in enumerate(titles)] + [ch(title="Add translations guide", ref="#9")]
    out = heuristic_notes(cs)
    assert out["improved"] == ["Updated translations (4 changes: #0, #1, #2, #3)"]
    assert out["new"] == ["Added translations guide (#9)"]


def test_plain_rewrites_titles_for_users():
    from shipnotes.risk import plain
    assert plain("Add CSV export", "new") == "Added CSV export"
    assert plain("Support Groq as an LLM provider alongside Nebius", "new") == \
        "Added support for Groq as an LLM provider alongside Nebius"
    assert plain("Default Groq model to gpt-oss-120b with low reasoning effort; clean check errors", "improved") == \
        "Groq model now defaults to gpt-oss-120b with low reasoning effort"
    assert plain("Collapse repeated fallback notes; make .env.example safe to source", "improved") == \
        "Collapsed repeated fallback notes and made .env.example safe to source"
    assert plain("Speed up search", "improved") == "Sped up search"
    assert plain("Crash when saving an empty draft", "fixed") == "Fixed crash when saving an empty draft"
    assert plain("Dark mode", "new", "feat") == "Added dark mode"
    assert plain("Fixes API timeout", "fixed") == "Fixed API timeout"
    assert plain("API timeouts on login", "fixed") == "Fixed API timeouts on login"
    assert plain("Make search faster", "improved") == "Made search faster"
    assert plain("Shipnotes v1: chat agent", "improved") == "Shipnotes v1: chat agent"  # unknown verb: left as is


def test_internal_only_changes_leave_user_notes():
    assert classify(ch(title="Add shipping checklist", files=[("CHECKLIST.md", 29, 0)]))[0] is None
    assert classify(ch(title="Make pytest find the package", files=[("pytest.ini", 2, 0), ("README.md", 1, 1)]))[0] is None
    assert classify(ch(title="Add tests", files=[("tests/test_a.py", 20, 0)]))[0] is None
    # README-only and real code changes still count
    assert classify(ch(title="Document setup", files=[("README.md", 4, 1)]))[0] == "improved"
    assert classify(ch(title="Add export", files=[("src/export.py", 40, 0), ("tests/test_export.py", 9, 0)]))[0] == "new"
