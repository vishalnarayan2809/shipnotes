// Browser version of shipnotes/github.py: the same requests and caps, sent from the
// visitor's browser to GitHub's public API (no token, so GitHub allows 60 requests an hour).
import {
  MAX_PRS, MAX_COMMITS, MAX_FILES, parsePull, parseFiles, mergedInWindow, isMergeOrPrCommit, commitChange,
} from "./shipnotes.js";

const API = "https://api.github.com";
export const REQUEST_TIMEOUT_MS = 6000; // GITHUB_TIMEOUT in service.py
export const FETCH_BUDGET_MS = 11000; // GITHUB_BUDGET in service.py

export class GitHubError extends Error {}

async function get(path, params, repo, signal) {
  const url = new URL(API + path);
  for (const [k, v] of Object.entries(params || {})) url.searchParams.set(k, v);
  const timer = AbortSignal.timeout ? AbortSignal.timeout(REQUEST_TIMEOUT_MS) : undefined;
  const sig = timer && AbortSignal.any ? AbortSignal.any([signal, timer]) : signal;
  let resp;
  try {
    resp = await fetch(url, { headers: { Accept: "application/vnd.github+json" }, signal: sig });
  } catch (e) {
    if (signal.aborted) throw new GitHubError("GitHub is responding slowly right now. Please try again in a minute.");
    throw new GitHubError(`Couldn't reach GitHub (${e.name}). Please try again.`);
  }
  if (resp.status === 404) throw new GitHubError(`I couldn't find a public repo called \`${repo}\`.`);
  if ((resp.status === 403 || resp.status === 429) && (resp.headers.get("x-ratelimit-remaining") === "0" || (await resp.clone().text()).toLowerCase().includes("rate limit"))) {
    throw new GitHubError("GitHub's API rate limit for your network is used up for now (60 requests an hour without sign-in). Please try again later, or look at the example above.");
  }
  if (resp.status >= 400) throw new GitHubError(`GitHub returned an error (${resp.status}) for \`${repo}\`.`);
  return resp;
}

/** Requests left for this visitor; GitHub doesn't count this call against the limit. */
export async function rateLimit() {
  try {
    const r = await fetch(API + "/rate_limit");
    const j = await r.json();
    return { remaining: j.resources.core.remaining, reset: new Date(j.resources.core.reset * 1000) };
  } catch {
    return null;
  }
}

/** Same result shape as github.fetch_changes: { changes, caveats, requests }. */
export async function fetchChanges(repo, days, onProgress = () => {}) {
  const since = new Date(Date.now() - days * 86400000);
  const caveats = [];
  const ctl = new AbortController();
  const budget = setTimeout(() => ctl.abort(), FETCH_BUDGET_MS);
  let requests = 0;
  const call = (path, params) => { requests += 1; return get(path, params, repo, ctl.signal); };
  try {
    onProgress("Reading merged pull requests and commits…");
    const [pullsR, commitsR] = await Promise.all([
      call(`/repos/${repo}/pulls`, { state: "closed", sort: "updated", direction: "desc", per_page: 100 }),
      call(`/repos/${repo}/commits`, { since: since.toISOString(), per_page: 100 }),
    ]);
    let merged = mergedInWindow(await pullsR.json(), since);
    if (merged.length > MAX_PRS) caveats.push(`${merged.length} PRs merged in this window; I looked at the latest ${MAX_PRS}.`);
    merged = merged.slice(0, MAX_PRS);
    const changes = merged.map(parsePull);
    const titles = new Set(changes.map((c) => c.title));
    let direct = (await commitsR.json()).filter((c) => !isMergeOrPrCommit(c, titles));
    direct = direct.slice(0, merged.length ? Math.min(5, MAX_COMMITS) : MAX_COMMITS);
    const commitChanges = direct.map(commitChange);

    onProgress(`Reading the files of ${changes.length + commitChanges.length} changes…`);
    const prFiles = async (ch) => {
      try {
        const data = await (await call(`/repos/${repo}/pulls/${ch.ref.slice(1)}/files`, { per_page: MAX_FILES })).json();
        ch.files = parseFiles(data);
        ch.filesTruncated = data.length >= MAX_FILES;
      } catch { ch.filesTruncated = true; }
    };
    const commitFiles = async (ch, sha) => {
      try {
        const data = (await (await call(`/repos/${repo}/commits/${sha}`)).json()).files || [];
        ch.files = parseFiles(data.slice(0, MAX_FILES));
        ch.filesTruncated = data.length >= MAX_FILES;
      } catch { ch.filesTruncated = true; }
    };
    await Promise.all([...changes.map(prFiles), ...commitChanges.map((ch, i) => commitFiles(ch, direct[i].sha))]);
    if (ctl.signal.aborted) throw new GitHubError("GitHub is responding slowly right now. Please try again in a minute.");
    const all = [...changes, ...commitChanges];
    if (all.some((c) => c.filesTruncated)) caveats.push("File lists for some changes were incomplete, so the risk check may miss something.");
    return { changes: all, caveats, requests };
  } finally {
    clearTimeout(budget);
  }
}
