# Shipnotes

A Fetch.ai uAgent you talk to on ASI:One. Name a public GitHub repo and a time window and it replies with:

1. **Release notes for end users**, grouped as New / Improved / Fixed
2. **Risky changes for reviewers**: breaking API changes, migrations, dependency bumps, auth/security files, CI changes, large diffs without tests

Built for Merry Shipmas (Fetch.ai "Hire Your Next Agent"; Nebius "Run on Open Models" when run with a Nebius key).

**Demo request:** `What shipped in fastapi/fastapi in the last 7 days?`

**Try it without an account:** the page in [`docs/`](docs/) (served by GitHub Pages) shows a real run and lets anyone run
Shipnotes' rule path on any public repo straight from their browser: same GitHub requests, same risk rules,
notes grouped from titles (the ASI:One agent adds the model-written notes). `docs/assets/shipnotes.js` is a 1:1 port of
`request.py`/`risk.py`; `node --test tests/js/parity.test.mjs` checks it against the Python answers in `tests/js/fixtures.json`.

## How a request flows

```
ASI:One user
   │ ChatMessage (Agent Chat Protocol 0.3.0)
   ▼
agent.py ── ack ──► user
   │ answer(text)
   ▼
shipnotes/request.py   "fastapi/fastapi last 7 days" -> ("fastapi/fastapi", 7)
shipnotes/github.py    2 list calls in parallel, then ≤30 file-list calls in parallel   (~1-4 s)
shipnotes/risk.py      path/title rules -> risk list + fallback notes               (<10 ms)
shipnotes/llm.py       1 call to an open model (Groq/Nebius), JSON out, hard deadline  (budget: rest of 17 s)
shipnotes/service.py   merge, cache 10 min, render markdown
   │ ChatMessage(text + end-session)
   ▼
ASI:One user
```

If the model is slow, errors, or returns bad JSON, the reply uses the rule-based notes instead, so it still arrives inside the time budget. The risk list always comes from the rules; the model can add items, but only for PRs that are really in the window.

## Setup

Needs **Python 3.10+** (uAgents requires it; tested on 3.13). macOS ships 3.9, so install a newer one first, e.g. `brew install python@3.12`.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env    # fill it in
set -a; source .env; set +a
```

| Variable | Needed | What it is |
|---|---|---|
| `AGENT_SEED` | yes | Secret phrase that fixes the agent's address. Same seed = same address. |
| `GROQ_API_KEY` | for model notes | Groq key (free tier, open-weight models). From console.groq.com. |
| `NEBIUS_API_KEY` | for the Nebius Power-Up | Nebius Token Factory key. Used if it's the only key, or with `LLM_PROVIDER="nebius"`. |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_BASE_URL` | no | Overrides. Run `scripts/check_llm.py` to list models. |

With no LLM key at all, notes are grouped from PR titles; the risk list is the same either way.
| `GITHUB_TOKEN` | recommended | Without one GitHub allows 60 requests/hour per IP (about 3-5 jobs). Fine-grained token with public-repo read-only access is enough. |

## Run

```bash
pytest -q                                              # unit tests (expect 37 passed)
python scripts/check_llm.py                            # verify key, model, latency
python -m shipnotes.cli "fastapi/fastapi last 7 days"  # one job, no agent, prints timing
AGENT_MAILBOX=false python scripts/chat_smoke.py       # chat protocol round trip, in-process
python agent.py                                        # the real agent (mailbox mode)
node --test tests/js/parity.test.mjs                   # guest page rules == Python rules
PYTHONPATH=. python tests/js/make_fixtures.py          # refresh fixtures after changing risk.py/request.py
PYTHONPATH=. python scripts/build_guest_sample.py      # refresh the example on the guest page
python -m http.server -d docs 8000                     # preview the guest page at localhost:8000
```

`python agent.py` prints the agent address and an **Agent inspector** link. Open it and connect the agent's mailbox on Agentverse; then ASI:One can reach it even though it runs on your machine.

## Python notes for a JS/TS developer

- `async def` / `await` work like JS async functions; `asyncio.gather(...)` is `Promise.all(...)`; `asyncio.wait_for(x, t)` is a `Promise.race` with a timeout.
- `@chat.on_message(ChatMessage)` is a decorator: it registers the function as the handler for that message type, like `emitter.on("ChatMessage", fn)`.
- `Model` classes (from uAgents) are Pydantic models: typed, validated JSON, like a zod schema plus a class.
- `.venv` is the project-local `node_modules`; `requirements.txt` is `package.json` dependencies with pinned versions.
- `python -m shipnotes.cli` is like `node ./shipnotes/cli.js`, run from the project root.

## Limits

- Public repos, default branch only. Up to 25 merged PRs (newest first) and up to 10 direct commits per job; max window 31 days.
- Merged PRs are found from the 100 most recently updated closed PRs; extremely busy repos may lose a few older merges.

## License

[MIT](LICENSE)
