import { parseRequest, buildReport, renderMarkdown, MAX_RISKS_SHOWN, MAX_DAYS } from "./shipnotes.js";
import { fetchChanges, rateLimit, GitHubError } from "./github.js";
import { SAMPLE } from "./sample.js";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Inline `code` in notes and errors, everything else escaped.
const inline = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");
const safeUrl = (u) => (/^https:\/\/github\.com\//.test(u) ? u : "#");
const CACHE_MS = 10 * 60 * 1000;

function reportHtml(r, meta) {
  const parts = [`<h3 class="rn-title">Release notes: <code>${esc(r.repo)}</code> <span>last ${r.days} day${r.days !== 1 ? "s" : ""}</span></h3>`];
  if (r.changeCount === 0) {
    parts.push(`<p class="muted">Nothing was merged or committed to the default branch in this window.</p>`);
  } else {
    let any = false;
    for (const [key, heading, cls] of [["new", "New", "tag-new"], ["improved", "Improved", "tag-imp"], ["fixed", "Fixed", "tag-fix"]]) {
      if (!r[key].length) continue;
      any = true;
      parts.push(`<h4><span class="tag ${cls}">${heading}</span></h4><ul>${r[key].map((i) => `<li>${inline(i)}</li>`).join("")}</ul>`);
    }
    if (!any) parts.push(`<p class="muted">No user-facing changes: everything merged was internal (CI, deps, refactors).</p>`);
    parts.push(`<h4 class="risk-h">Risky changes, for reviewers</h4>`);
    if (r.risks.length) {
      const shown = r.risks.slice(0, MAX_RISKS_SHOWN).map((k) =>
        `<li><a href="${esc(safeUrl(k.url))}" target="_blank" rel="noopener">${esc(k.ref)}</a> ${esc(k.title)}<div class="why">${k.reasons.map((x) => `<span>${esc(x)}</span>`).join("")}</div></li>`);
      if (r.risks.length > MAX_RISKS_SHOWN) shown.push(`<li class="muted">…and ${r.risks.length - MAX_RISKS_SHOWN} more</li>`);
      parts.push(`<ul class="risks">${shown.join("")}</ul>`);
    } else {
      parts.push(`<p class="muted">Nothing flagged (no migrations, dependency bumps, auth files or big untested diffs).</p>`);
    }
  }
  parts.push(`<p class="foot">${esc(meta)}</p>`);
  for (const n of r.notes) parts.push(`<p class="foot">Note: ${inline(n)}</p>`);
  return parts.join("");
}

function showSample() {
  $("#sample-request").textContent = SAMPLE.request;
  $("#sample-input").innerHTML = SAMPLE.input.map((c) =>
    `<li><a href="${esc(safeUrl(c.url))}" target="_blank" rel="noopener"><code>${esc(c.ref)}</code></a> ${esc(c.title)} <span class="muted">${c.files} file${c.files !== 1 ? "s" : ""}, +${c.additions} −${c.deletions}</span></li>`).join("");
  $("#sample-count").textContent = `${SAMPLE.input.length} commits`;
  $("#sample-output").innerHTML = reportHtml(SAMPLE.report, `${SAMPLE.report.changeCount} changes scanned, captured ${SAMPLE.capturedAt}.`);
}

function cacheGet(key) {
  try {
    const hit = JSON.parse(sessionStorage.getItem(key) || "null");
    return hit && Date.now() - hit.t < CACHE_MS ? hit : null;
  } catch { return null; }
}
function cacheSet(key, value) {
  try { sessionStorage.setItem(key, JSON.stringify({ t: Date.now(), ...value })); } catch { /* storage blocked in some frames */ }
}

let lastMarkdown = "";
async function run(text) {
  const out = $("#live-output");
  const status = $("#live-status");
  const btn = $("#run");
  const req = parseRequest(text);
  $("#live").hidden = false;
  if (!req.repo) {
    status.textContent = "";
    out.innerHTML = `<p>Give me a public GitHub repo and, if you like, a time window. Try <code>fastapi/fastapi last 7 days</code> or <code>pallets/flask past 2 weeks</code>. Default 7 days, max ${MAX_DAYS}.</p>`;
    return;
  }
  const key = `sn:${req.repo.toLowerCase()}:${req.days}`;
  const hit = cacheGet(key);
  if (hit) {
    out.innerHTML = hit.html;
    lastMarkdown = hit.md;
    status.textContent = "Shown from this tab's 10-minute cache.";
    return;
  }
  btn.disabled = true;
  out.innerHTML = "";
  status.textContent = "Checking GitHub's limit for your network…";
  const t0 = performance.now();
  try {
    const rl = await rateLimit();
    if (rl && rl.remaining < 3) {
      throw new GitHubError(`GitHub's API limit for your network is used up until ${rl.reset.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} (60 requests an hour without sign-in). The example above shows a real run.`);
    }
    const { changes, caveats, requests } = await fetchChanges(req.repo, req.days, (m) => { status.textContent = m; });
    const report = buildReport(req.repo, req.days, changes, caveats);
    const secs = (performance.now() - t0) / 1000;
    let md = renderMarkdown(report, secs);
    if (req.clamped) md += `\n_Note: I capped the window at ${MAX_DAYS} days to stay fast._`;
    const meta = `${report.changeCount} changes scanned in ${secs.toFixed(1)}s with ${requests} GitHub requests from your browser.`;
    const html = reportHtml(report, meta) + (req.clamped ? `<p class="foot">Note: I capped the window at ${MAX_DAYS} days to stay fast.</p>` : "");
    out.innerHTML = html;
    lastMarkdown = md;
    status.textContent = "";
    cacheSet(key, { html, md });
  } catch (e) {
    status.textContent = "";
    const msg = e instanceof GitHubError ? e.message : "Sorry, something went wrong while reading that repo. Please try again.";
    out.innerHTML = `<p class="err">${inline(msg)}</p>`;
    if (!(e instanceof GitHubError)) console.error(e);
  } finally {
    btn.disabled = false;
  }
}

function copy(text, btn) {
  const done = () => { const old = btn.textContent; btn.textContent = "Copied"; setTimeout(() => { btn.textContent = old; }, 1500); };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, () => {});
}

showSample();
$("#try").addEventListener("submit", (e) => { e.preventDefault(); run($("#q").value); });
for (const chip of document.querySelectorAll("[data-q]")) {
  chip.addEventListener("click", () => { $("#q").value = chip.dataset.q; run(chip.dataset.q); });
}
$("#copy-md").addEventListener("click", (e) => copy(lastMarkdown, e.currentTarget));
$("#copy-sample-md").addEventListener("click", (e) => copy(SAMPLE.markdown, e.currentTarget));
$("#copy-ask").addEventListener("click", (e) => copy($("#ask").textContent, e.currentTarget));
const pre = new URLSearchParams(location.search).get("q");
if (pre) { $("#q").value = pre; run(pre); }
