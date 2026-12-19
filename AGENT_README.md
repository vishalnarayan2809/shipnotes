# Shipnotes

**What shipped this week, in words your users understand, plus what your reviewers should double-check.**

Name a public GitHub repo and a time window. Shipnotes reads the merged pull requests and direct commits and replies with:

1. **Release notes for end users**, grouped as *New*, *Improved* and *Fixed*.
2. **Risky changes for reviewers**: breaking API changes, database migrations, dependency bumps, auth/security files, CI changes, and large diffs with no tests.

## Try it

> What shipped in fastapi/fastapi in the last 7 days?

Other forms: `vercel/next.js past 2 weeks`, `https://github.com/pallets/flask last month`.
Default window is 7 days, maximum 31.

## How it works

- GitHub public REST API (merged PRs, files changed, direct commits), fetched concurrently and capped so replies arrive in well under 20 seconds.
- One call to an open-weight model on Nebius writes the notes; deterministic file-path rules always produce the risk list, so it still works if the model is slow.
- Results are cached for 10 minutes per repo and window.

Public repos only. No sign-in needed.
