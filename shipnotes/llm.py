"""One call to an open-weight model (Groq or Nebius, both OpenAI-compatible) that writes both sections."""
from __future__ import annotations

import json
import os
import re

from openai import AsyncOpenAI

from .models import Change, Risk

# provider -> (base URL, default open-weight model, API key env var, display name)
# Defaults are overridable via LLM_BASE_URL / LLM_MODEL; confirm them in the provider's console.
PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY", "Groq"),
    "nebius": ("https://api.studio.nebius.com/v1/", "meta-llama/Llama-3.3-70B-Instruct", "NEBIUS_API_KEY", "Nebius"),
}

SYSTEM = """You write release notes for END USERS of a software project, and a short risk list for code REVIEWERS.
You get a JSON list of changes (merged PRs or commits) with titles, labels, a body excerpt and changed files.
You also get pre-computed heuristic risk flags.

Return ONLY a JSON object with this shape:
{"new": [string], "improved": [string], "fixed": [string],
 "risks": [{"ref": string, "reason": string}]}

Rules for release notes:
- Plain language a user understands; describe the benefit, not the code. One short sentence each.
- Never copy a PR or commit title. Rewrite it as what changed for the person using the software.
  Title "Add CSV export for reports" -> "You can now export reports as CSV files (#123)".
  Title "Cap search timeout at 5s; fix lint" -> "Search now stops after 5 seconds instead of hanging (#124)".
- End every item with the change ref in parentheses, e.g. "(#123)". You may merge related changes: "(#12, #15)".
- Leave out internal-only work (CI, refactors with no user effect, test-only, dependency bot bumps, typo fixes in code comments).
- Never invent features that aren't in the input.
Rules for risks:
- Include every heuristic flag you agree with, rephrased in one short clause for a reviewer.
- Add others only if clearly visible in the input (breaking API, migration, dependency bump, auth/security files, large diff without tests).
"""


class LLMError(Exception):
    pass


def provider() -> str | None:
    """LLM_PROVIDER if set, else the first provider whose API key is present (Groq first)."""
    chosen = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if chosen:
        return chosen if chosen in PROVIDERS else None
    for name, (_, _, key_env, _) in PROVIDERS.items():
        if os.environ.get(key_env):
            return name
    return None


def configured() -> bool:
    p = provider()
    return bool(p and os.environ.get(PROVIDERS[p][2]))


def _env(name: str, legacy: str, default: str) -> str:
    return os.environ.get(name) or os.environ.get(legacy) or default


def model_name() -> str:
    p = provider() or "groq"
    return _env("LLM_MODEL", f"{p.upper()}_MODEL", PROVIDERS[p][1])


def base_url() -> str:
    p = provider() or "groq"
    return _env("LLM_BASE_URL", f"{p.upper()}_BASE_URL", PROVIDERS[p][0])


def provider_label() -> str:
    p = provider()
    return PROVIDERS[p][3] if p else "no model"


def extra_params(model: str) -> dict:
    """Reasoning models (gpt-oss) think before answering; keep that short so we stay under 20 s."""
    if "gpt-oss" in model.lower():
        return {"reasoning_effort": "low"}
    return {}


def _client(timeout: float) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=base_url(),
        api_key=os.environ[PROVIDERS[provider()][2]],
        timeout=timeout,
        max_retries=0,
    )


def build_payload(changes: list[Change], risks: list[Risk]) -> str:
    items = []
    for c in changes:
        files = sorted(c.files, key=lambda f: -(f.additions + f.deletions))[:8]
        items.append({
            "ref": c.ref,
            "type": c.kind,
            "title": c.title,
            "labels": c.labels[:5],
            "body": re.sub(r"\s+", " ", c.body)[:300],
            "files": [f"{f.path} (+{f.additions}/-{f.deletions})" for f in files],
            "more_files": max(0, len(c.files) - len(files)),
        })
    flags = [{"ref": r.ref, "flags": r.reasons} for r in risks]
    return json.dumps({"changes": items, "heuristic_risk_flags": flags}, ensure_ascii=False)


def parse_output(text: str) -> dict:
    """Pull the JSON object out of the model's reply and validate its shape."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("no JSON object in model output")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"bad JSON from model: {e}") from e
    out: dict = {}
    for key in ("new", "improved", "fixed"):
        val = data.get(key) or []
        if not isinstance(val, list):
            raise LLMError(f"'{key}' is not a list")
        out[key] = [str(x).strip() for x in val if str(x).strip()]
    risks = []
    for r in data.get("risks") or []:
        if isinstance(r, dict) and r.get("ref") and r.get("reason"):
            risks.append({"ref": str(r["ref"]).strip(), "reason": str(r["reason"]).strip()})
    out["risks"] = risks
    return out


async def write_notes(changes: list[Change], risks: list[Risk], repo: str, days: int,
                      timeout: float) -> dict:
    if not configured():
        raise LLMError("no LLM API key set (GROQ_API_KEY or NEBIUS_API_KEY)")
    client = _client(timeout)
    user = f"Repository: {repo}\nWindow: last {days} days\n\n{build_payload(changes, risks)}"
    try:
        resp = await client.chat.completions.create(
            model=model_name(),
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            temperature=0.2,
            max_tokens=2500,
            response_format={"type": "json_object"},
            **extra_params(model_name()),
        )
    except Exception as e:  # timeouts, HTTP errors, unsupported response_format...
        raise LLMError(f"{type(e).__name__}: {e}") from e
    return parse_output(resp.choices[0].message.content or "")
