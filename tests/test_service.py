import pytest

from shipnotes import llm, service
from shipnotes.models import Change, FileChange, Risk


def test_parse_output_strips_fences_and_validates():
    out = llm.parse_output('```json\n{"new": ["A (#1)"], "improved": [], "fixed": null,'
                           ' "risks": [{"ref": "#2", "reason": "migration"}, {"bad": 1}]}\n```')
    assert out == {"new": ["A (#1)"], "improved": [], "fixed": [], "risks": [{"ref": "#2", "reason": "migration"}]}
    with pytest.raises(llm.LLMError):
        llm.parse_output("sorry, no")
    with pytest.raises(llm.LLMError):
        llm.parse_output('{"new": "not a list"}')


def test_merge_risks_ignores_invented_refs():
    changes = [Change("pr", "#1", "a", "u1"), Change("pr", "#2", "b", "u2")]
    heur = [Risk("#1", "a", "u1", ["migration"])]
    merged = service.merge_risks(heur, [{"ref": "#1", "reason": "dup"}, {"ref": "2", "reason": "auth"},
                                        {"ref": "#999", "reason": "made up"}], changes)
    assert [(r.ref, r.reasons) for r in merged] == [("#1", ["migration"]), ("#2", ["auth"])]


@pytest.mark.asyncio
async def test_answer_without_repo_returns_help():
    assert "Shipnotes" in await service.answer("hi there")


@pytest.mark.asyncio
async def test_answer_falls_back_when_model_fails(monkeypatch):
    changes = [Change("pr", "#5", "fix: login loop", "u", files=[FileChange("src/auth/login.ts", 3, 1)])]

    async def fake_fetch(repo, days, timeout):
        return changes, []

    async def broken_llm(*a, **k):
        raise llm.LLMError("boom")

    monkeypatch.setattr(service, "fetch_changes", fake_fetch)
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "write_notes", broken_llm)
    service._cache.clear()
    out = await service.answer("o/r")
    assert "### Fixed" in out and "Login loop (#5)" in out
    assert "auth/security" in out and "slow or unavailable" in out
