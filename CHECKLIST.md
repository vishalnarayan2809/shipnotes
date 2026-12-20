# Shipnotes: shipping checklist (Merry Shipmas)

Entries close Mon Dec 21, 2026, 1:29 PM IST. People's Choice voting opens Sun Dec 20, 1:30 PM IST.
Requirements below come from the event dashboard; check them against Fetch.ai's and Merry Shipmas's own docs.

## Done (v1)
- [x] uAgent with Agent Chat Protocol 0.3.0 (`agent.py`), manifest published, mailbox mode
- [x] GitHub fetcher: merged PRs + direct commits, concurrent, capped (25 PRs / 10 commits / 31 days)
- [x] One open-model call (Groq or Nebius) returns notes + risks as JSON; falls back to rules if slow or broken
- [x] Rule-based risk list: breaking, migrations, deps, auth/security, CI, large diff without tests
- [x] 17 s job budget (GitHub capped at 11 s), 10-minute cache, shared in-flight jobs
- [x] 31 unit tests; in-process chat round trip (`scripts/chat_smoke.py`)

## Not yet verified (the build container couldn't reach these)
- [ ] `python scripts/check_llm.py`: confirm provider (Groq or Nebius), model, latency
- [ ] `python -m shipnotes.cli "fastapi/fastapi last 7 days"` plus 2 more repos: note timings (target < 20 s)

## Launch
- [ ] Hosting: laptop (must stay on through voting) or a small VM
- [ ] `python agent.py` -> open the Agent inspector link -> connect the mailbox on Agentverse
- [ ] Agentverse profile shows AGENT_README.md; agent is searchable from ASI:One
- [ ] Verify the agent address in the Merry Shipmas app
- [ ] Connect Fetch.ai's user counter (follow Fetch.ai's instructions)
- [ ] Copy the ASI:One direct link; example request: `What shipped in fastapi/fastapi in the last 7 days?`
- [ ] Confirm it works without a password (try from a logged-out browser)

## Feedback round
- [ ] Test two other teams' apps
- [ ] Get two testers to try Shipnotes; note what they asked and any failures
