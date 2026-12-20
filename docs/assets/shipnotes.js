// Shipnotes rules, ported 1:1 from shipnotes/request.py, shipnotes/risk.py and the
// non-model parts of shipnotes/github.py + shipnotes/service.py, so the guest demo
// gives the same answer the agent gives when its model step is skipped.
// Parity with the Python code is checked by tests/js/parity.test.mjs.

export const DEFAULT_DAYS = 7;
export const MAX_DAYS = 31;
export const MAX_PRS = 25;
export const MAX_COMMITS = 10;
export const MAX_FILES = 100;
export const BODY_CHARS = 600;
export const LARGE_DIFF = 400;
export const MAX_RISKS_SHOWN = 8;
export const GROUP_MIN = 3;

const W = "[\\p{L}\\p{N}_]"; // Python's Unicode \w

// ---------------------------------------------------------------- request.py
const REPO_URL = /github\.com\/([A-Za-z0-9-]+)\/([A-Za-z0-9._-]+)/i;
const REPO_BARE = new RegExp(
  "(?<![" + W.slice(1, -1) + "./-])([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})(?![" + W.slice(1, -1) + "/])",
  "gu",
);
const WINDOW = /(?:last|past|previous)?\s*(\d{1,3})\s*(day|days|d|week|weeks|w|month|months)\b/i;
const WORD_WINDOW = /\b(?:last|past|this)\s+(day|week|fortnight|month)\b/i;

function cleanName(name) {
  name = name.replace(/[.,;:!?)]+$/, "");
  if (name.endsWith(".git")) name = name.slice(0, -4);
  return name;
}

export function parseRequest(text) {
  text = text || "";
  let repo = null;
  const m = REPO_URL.exec(text);
  if (m) {
    repo = `${m[1]}/${cleanName(m[2])}`;
  } else {
    for (const b of text.matchAll(REPO_BARE)) {
      const owner = b[1];
      const name = cleanName(b[2]);
      if (/^\d+$/.test(owner) || /^\d+$/.test(name) || ["or", "and"].includes(name.toLowerCase())) continue;
      repo = `${owner}/${name}`;
      break;
    }
  }
  let days = DEFAULT_DAYS;
  const w = WINDOW.exec(text);
  if (w) {
    let n = parseInt(w[1], 10);
    const unit = w[2].toLowerCase();
    if (unit.startsWith("w")) n *= 7;
    else if (unit.startsWith("m")) n *= 30;
    days = n;
  } else {
    const ww = WORD_WINDOW.exec(text);
    if (ww) days = { day: 1, week: 7, fortnight: 14, month: 30 }[ww[1].toLowerCase()];
  }
  let clamped = false;
  if (days < 1) { days = 1; clamped = true; }
  if (days > MAX_DAYS) { days = MAX_DAYS; clamped = true; }
  return { repo, days, clamped };
}

// ---------------------------------------------------------------- risk.py
const MIGRATION = /(^|\/)(migrations?|migrate|alembic|db\/migrate|prisma\/migrations)\/|\.sql$|(^|\/)schema\.(prisma|rb|sql)$/i;
const DEP_FILES = new Set([
  "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock",
  "requirements.txt", "pyproject.toml", "poetry.lock", "pipfile", "pipfile.lock", "uv.lock",
  "setup.py", "setup.cfg", "go.mod", "go.sum", "cargo.toml", "cargo.lock", "gemfile",
  "gemfile.lock", "composer.json", "composer.lock", "pom.xml", "build.gradle",
  "build.gradle.kts", "gradle.properties", "mix.exs", "mix.lock", "pubspec.yaml", "pubspec.lock",
]);
const LOCKFILES = new Set([
  "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock", "poetry.lock",
  "pipfile.lock", "uv.lock", "go.sum", "cargo.lock", "gemfile.lock", "composer.lock", "mix.lock",
  "pubspec.lock",
]);
const DEP_WORDS = /\b(deps?|dependenc\w*|bump|upgrade|downgrade|pin|unpin|requirements?)\b/i;
const DEP_BOTS = new Set(["dependabot[bot]", "renovate[bot]", "dependabot", "renovate"]);
const SECURITY_WORDS = new Set([
  "auth", "authn", "authz", "authentication", "authorization", "oauth", "oauth2", "oidc", "saml",
  "jwt", "login", "logout", "session", "password", "passwd", "secret", "credential", "crypto",
  "permission", "rbac", "acl", "csrf", "cors", "security", "sanitize", "sanitizer", "token",
]);

function isSecurityPath(path) {
  const words = path.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase().split(/[^a-z0-9]+/);
  return words.some((w) => SECURITY_WORDS.has(w) || SECURITY_WORDS.has(w.replace(/s+$/, "")));
}

const CI = /^\.github\/workflows\/|(^|\/)Dockerfile$|^\.gitlab-ci\.yml$/i;
const TEST = /(^|\/)(tests?|__tests__|spec|specs|e2e)\/|[._-](test|spec)\.[a-z]+$|_test\.go$|^test_/i;
const DOCS = /\.(md|mdx|rst|txt)$|(^|\/)docs?\//i;
const API_SURFACE = /\.(proto|graphql|d\.ts)$|(^|\/)(openapi|swagger)[^/]*\.(ya?ml|json)$/i;
const MAYBE_BREAKING = new RegExp(
  "\\b(drop(s|ped)?|remove[sd]?|delete[sd]?)\\s+(support|deprecated|python|node|the\\s+" + W + "+\\s+(option|flag|api|endpoint))" +
  "|\\brenamed?\\b.*\\b(option|flag|api|endpoint|parameter|argument)\\b",
  "iu",
);
const BREAKING_TITLE = new RegExp("^" + W + "+(\\([^)]*\\))?!:|\\bbreaking\\b", "iu");

const basename = (p) => p.split("/").pop().toLowerCase();
const isDepFile = (p) => { const b = basename(p); return DEP_FILES.has(b) || new RegExp("^requirements(" + W + "|[.-])*\\.(txt|in)$", "u").test(b); };
const sum = (xs) => xs.reduce((a, b) => a + b, 0);

export function assess(change) {
  const reasons = [];
  const files = change.files || [];
  const paths = files.map((f) => f.path);
  const labels = new Set((change.labels || []).map((l) => l.toLowerCase()));
  const body = change.body || "";

  if (BREAKING_TITLE.test(change.title) || body.toLowerCase().includes("breaking change") || [...labels].some((l) => l.includes("breaking"))) {
    reasons.push("marked as a breaking change");
  } else if (MAYBE_BREAKING.test(change.title)) {
    reasons.push("possibly breaking (drops/removes support or behaviour)");
  }
  const apiFiles = files.filter((f) => API_SURFACE.test(f.path));
  if (apiFiles.length) {
    const removed = apiFiles.filter((f) => f.status === "removed" || f.deletions > f.additions);
    reasons.push(removed.length ? `removes from API definition (${removed[0].path})` : `changes API definition (${apiFiles[0].path})`);
  }

  const mig = paths.filter((p) => MIGRATION.test(p));
  if (mig.length) reasons.push(`database migration (${mig[0]}${mig.length > 1 ? " +" + (mig.length - 1) : ""})`);

  const deps = paths.filter(isDepFile);
  const depRelated =
    DEP_BOTS.has((change.author || "").toLowerCase()) ||
    deps.some((p) => LOCKFILES.has(basename(p))) ||
    (deps.length > 0 && DEP_WORDS.test(change.title)) ||
    deps.some((p) => basename(p).startsWith("requirements"));
  if (depRelated) {
    const names = [...new Set(deps.map(basename))].sort().slice(0, 3);
    reasons.push("dependency change" + (deps.length ? ` (${names.join(", ")})` : ""));
  }

  const sec = paths.filter(isSecurityPath);
  if (sec.length || labels.has("security") || labels.has("auth")) {
    reasons.push("touches auth/security code" + (sec.length ? ` (${sec[0]})` : ""));
  }
  const ci = paths.filter((p) => CI.test(p));
  if (ci.length) reasons.push(`changes CI/build pipeline (${ci[0]})`);

  const code = files.filter((f) => !DOCS.test(f.path) && !isDepFile(f.path));
  const size = sum(code.map((f) => f.additions + f.deletions));
  if (size >= LARGE_DIFF && !paths.some((p) => TEST.test(p))) reasons.push(`large change (${size} lines) with no test files`);
  return reasons;
}

export function findRisks(changes) {
  const risks = [];
  for (const c of changes) {
    const reasons = assess(c);
    if (reasons.length) risks.push({ ref: c.ref, title: c.title, url: c.url, reasons });
  }
  return risks.sort((a, b) => b.reasons.length - a.reasons.length); // stable, like Python
}

const CC = new RegExp("^(" + W + "+)(\\([^)]*\\))?!?:\\s*(.+)$", "u");
const NEW_WORDS = /^(add|adds|added|introduce|new|support|implement|enable)\b/i;
const FIX_WORDS = /\b(fix|fixes|fixed|bug|crash|regression|resolve|patch)\b/i;
const SKIP_TYPES = new Set(["chore", "ci", "build", "test", "tests", "style", "release", "refactor", "revert", "wip"]);
const GITMOJI = [
  ["✨", "new"], ["🎉", "new"], ["🚀", "new"],
  ["🐛", "fixed"], ["🚑", "fixed"], ["🩹", "fixed"], ["🔒", "fixed"],
  ["⚡", "improved"], ["💄", "improved"], ["♿", "improved"], ["🌐", "improved"], ["📝", "improved"],
  ["🔖", null], ["🔨", null], ["🔧", null], ["👷", null], ["💚", null], ["⬆", null], ["⬇", null], ["📌", null],
  ["✅", null], ["🧪", null], ["♻", null], ["🎨", null], ["🔥", null], ["🚨", null], ["👥", null], ["💸", null],
];
const NOISE = new RegExp(
  "^(update (the )?(release notes|changelog)|release (version )?v?\\d|v?\\d+\\.\\d+(\\.\\d+)?\\S*$|" +
  "(" + W + "|[@/-])+@\\d+\\.\\d+|merge (branch|pull request)|bump version|prepare release)",
  "iu",
);

const TOOLING_FILES = new Set([
  "pytest.ini", "tox.ini", "conftest.py", "noxfile.py", ".gitignore", ".gitattributes", ".dockerignore",
  ".editorconfig", ".pre-commit-config.yaml", "ruff.toml", ".ruff.toml", ".flake8", "mypy.ini", ".pylintrc",
  ".python-version", ".nvmrc", ".node-version", ".tool-versions", ".prettierrc", ".prettierignore",
  ".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintignore", "eslint.config.js", "eslint.config.mjs",
  "jest.config.js", "jest.config.ts", "vitest.config.ts", "vitest.config.js", "codecov.yml", ".coveragerc",
]);
const PLANNING_DOCS = new Set(["checklist.md", "todo.md", "contributing.md", "code_of_conduct.md", "changelog.md",
  "changes.md", "release_notes.md", "maintainers.md"]);

// Files end users never see: tests, CI, linters and tool config, planning docs.
function isInternalFile(path) {
  const b = basename(path);
  return TEST.test(path) || CI.test(path) || TOOLING_FILES.has(b) || PLANNING_DOCS.has(b);
}

// Every file is internal or docs, and at least one is internal (README touch-ups ride along).
function internalOnly(change) {
  const files = (change.files || []).map((f) => f.path);
  return files.length > 0 && files.every((p) => isInternalFile(p) || DOCS.test(p)) && files.some(isInternalFile);
}

const capFirst = (s) => { const a = Array.from(s); return a.length ? a[0].toUpperCase() + a.slice(1).join("") : s; };

export function classify(change) {
  const labels = new Set((change.labels || []).map((l) => l.toLowerCase()));
  let title = change.title.trim();
  let emojiSection = "unset";
  for (const [emo, sect] of GITMOJI) {
    if (title.startsWith(emo)) {
      emojiSection = sect;
      title = title.slice(emo.length).replace(/^[\ufe0f ]+/, "").trim();
      break;
    }
  }
  let ctype = null;
  const m = CC.exec(title);
  if (m) { ctype = m[1].toLowerCase(); title = m[3]; }
  title = capFirst(title.replace(/\s*\(#\d+\)$/, "").trim());

  if (DEP_BOTS.has((change.author || "").toLowerCase()) || SKIP_TYPES.has(ctype) || NOISE.test(title)) return [null, title];
  if (ctype === "deps" || (m && (m[2] || "").includes("deps"))) return [null, title];
  if (internalOnly(change)) return [null, title];
  if (emojiSection !== "unset") return [emojiSection, title];
  const has = (...xs) => xs.some((x) => labels.has(x));
  if (ctype === "feat" || has("feature", "enhancement", "new feature", "type: feature")) return ["new", title];
  if (ctype === "fix" || has("bug", "bugfix", "fix", "type: bug")) return ["fixed", title];
  const files = change.files || [];
  if (ctype === "docs" || (files.length && files.every((f) => DOCS.test(f.path)))) return ["improved", title];
  if (FIX_WORDS.test(change.title)) return ["fixed", title];
  if (NEW_WORDS.test(title)) return ["new", title];
  return ["improved", title];
}

// ---------- plain-language rewrite (risk.py: plain) ----------
const PAST = {
  add: "Added", introduce: "Introduced", implement: "Implemented", enable: "Enabled",
  include: "Included", allow: "Allowed", improve: "Improved", update: "Updated", make: "Made",
  document: "Documented", collapse: "Collapsed", cap: "Capped", remove: "Removed",
  rename: "Renamed", fix: "Fixed", resolve: "Resolved", handle: "Handled", prevent: "Prevented",
  avoid: "Avoided", reduce: "Reduced", increase: "Increased", upgrade: "Upgraded", move: "Moved",
  replace: "Replaced", simplify: "Simplified", clarify: "Clarified", polish: "Polished",
  tweak: "Tweaked", change: "Changed", drop: "Dropped", deprecate: "Deprecated", hide: "Hid",
  show: "Showed", display: "Displayed", cache: "Cached", limit: "Limited", restore: "Restored",
  create: "Created", export: "Exported", rewrite: "Rewrote", write: "Wrote", build: "Built",
  set: "Set", keep: "Kept", return: "Returned", group: "Grouped", sort: "Sorted", skip: "Skipped",
  warn: "Warned", respect: "Respected", accept: "Accepted", expose: "Exposed", rework: "Reworked",
  refine: "Refined", optimize: "Optimized", translate: "Translated", migrate: "Migrated",
  switch: "Switched", convert: "Converted", extend: "Extended", redesign: "Redesigned",
  speed: "Sped", clean: "Cleaned", let: "Let", stop: "Stopped", retry: "Retried",
};
const hasPast = (w) => Object.prototype.hasOwnProperty.call(PAST, w);
const INTERNAL_CLAUSE = /\b(lint\w*|typos?|tests?|pytest|ci|check errors?|refactor\w*|formatting|ruff|mypy|eslint|prettier|pre-commit)\b/i;

const lowerFirst = (s) => (s && (s.length === 1 || s[1] === s[1].toLowerCase()) ? s[0].toLowerCase() + s.slice(1) : s);

function past(clause, section, ctype) {
  let m = /^default\s+(.+?)\s+to\s+(.+)$/i.exec(clause);
  if (m) return `${m[1][0].toUpperCase()}${m[1].slice(1)} now defaults to ${m[2]}`;
  m = /^support\s+(.+)$/i.exec(clause);
  if (m) return `Added support for ${m[1]}`;
  const sp = clause.indexOf(" ");
  const first = sp === -1 ? clause : clause.slice(0, sp);
  const rest = sp === -1 ? "" : clause.slice(sp + 1);
  const w = first.toLowerCase();
  const base = hasPast(w) ? w : (w.endsWith("es") && hasPast(w.slice(0, -2)) ? w.slice(0, -2)
    : (w.endsWith("s") && hasPast(w.slice(0, -1)) ? w.slice(0, -1) : null));
  if (base) return (PAST[base] + " " + rest).trim();
  if (section === "fixed" && !w.startsWith("fix")) return "Fixed " + lowerFirst(clause);
  if (section === "new" && ctype === "feat") return "Added " + lowerFirst(clause);
  return clause;
}

/** Rewrite a commit-style title as a short past-tense line for users, without inventing anything. */
export function plain(title, section = null, ctype = null) {
  const clauses = title.split(/;\s+/).map((c) => c.trim()).filter(Boolean);
  if (!clauses.length) return title;
  let kept = clauses.filter((c) => !INTERNAL_CLAUSE.test(c));
  if (!kept.length) kept = clauses.slice(0, 1);
  const parts = kept.map((c, i) => (i === 0 ? past(c, section, ctype) : lowerFirst(past(c, null, null))));
  if (parts.length === 1) return parts[0];
  return parts.slice(0, -1).join(", ") + (parts.length > 2 ? ", and " : " and ") + parts[parts.length - 1];
}

function changeType(change) {
  let title = change.title.trim();
  for (const [emo] of GITMOJI) {
    if (title.startsWith(emo)) { title = title.slice(emo.length).replace(/^[\ufe0f ]+/, "").trim(); break; }
  }
  const m = CC.exec(title);
  return m ? m[1].toLowerCase() : null;
}

const GROUP_KEY = /^(.{6,}?)\s+(?:for|in|of)\s+\S/i;

export function heuristicNotes(changes) {
  const grouped = { new: [], improved: [], fixed: [] };
  for (const c of changes) {
    const [section, title] = classify(c);
    if (section) {
      const m = GROUP_KEY.exec(title);
      grouped[section].push([m ? m[1] : title, plain(title, section, changeType(c)), c.ref]);
    }
  }
  const out = {};
  for (const [section, items] of Object.entries(grouped)) {
    const counts = {};
    for (const [key] of items) counts[key] = (counts[key] || 0) + 1;
    const lines = [];
    const done = new Set();
    for (const [key, title, ref] of items) {
      if (counts[key] >= GROUP_MIN) {
        if (done.has(key)) continue;
        const refs = items.filter(([k]) => k === key).map(([, , r]) => r);
        const shown = refs.slice(0, 4).join(", ") + (refs.length > 4 ? ", ..." : "");
        lines.push(`${plain(key, section)} (${refs.length} changes: ${shown})`);
        done.add(key);
      } else {
        lines.push(`${title} (${ref})`);
      }
    }
    out[section] = lines;
  }
  return out;
}

// ---------------------------------------------------------------- github.py (pure parts)
export function parsePull(p) {
  return {
    kind: "pr", ref: `#${p.number}`, title: (p.title || "").trim(), url: p.html_url || "",
    author: (p.user || {}).login || "", body: (p.body || "").slice(0, BODY_CHARS),
    labels: (p.labels || []).map((l) => l.name || ""), files: [], filesTruncated: false,
  };
}

export function parseFiles(files) {
  return files.map((f) => ({
    path: f.filename || "", additions: Number(f.additions || 0), deletions: Number(f.deletions || 0), status: f.status || "modified",
  }));
}

export function mergedInWindow(pulls, since) {
  return pulls
    .filter((p) => p.merged_at && new Date(p.merged_at) >= since)
    .sort((a, b) => (a.merged_at < b.merged_at ? 1 : a.merged_at > b.merged_at ? -1 : 0));
}

export function isMergeOrPrCommit(c, prTitles) {
  const msg = ((c.commit || {}).message || "").trim();
  const first = msg ? msg.split(/\r\n|\r|\n/)[0] : "";
  if ((c.parents || []).length > 1) return true;
  if (first.startsWith("Merge pull request") || first.startsWith("Merge branch")) return true;
  if (first.trimEnd().endsWith(")") && first.includes("(#")) return true;
  return prTitles.has(first);
}

export function commitChange(c) {
  const msg = (c.commit || {}).message || "";
  const nl = msg.indexOf("\n");
  const first = nl === -1 ? msg : msg.slice(0, nl);
  const rest = nl === -1 ? "" : msg.slice(nl + 1);
  return {
    kind: "commit", ref: c.sha.slice(0, 7), title: first.trim(), url: c.html_url || "",
    author: (c.author || {}).login || ((c.commit || {}).author || {}).name || "",
    body: rest.trim().slice(0, BODY_CHARS), labels: [], files: [], filesTruncated: false,
  };
}

// ---------------------------------------------------------------- service.py (no-model path)
export function buildReport(repo, days, changes, caveats) {
  const sections = heuristicNotes(changes);
  return {
    repo, days, changeCount: changes.length, usedLlm: false,
    new: sections.new, improved: sections.improved, fixed: sections.fixed,
    risks: findRisks(changes), notes: caveats,
  };
}

export function renderMarkdown(r, totalSeconds = 0) {
  const lines = [`## Release notes: \`${r.repo}\` (last ${r.days} day${r.days !== 1 ? "s" : ""})`, ""];
  if (r.changeCount === 0) {
    lines.push("Nothing was merged or committed to the default branch in this window.");
  } else {
    let any = false;
    for (const [key, heading] of [["new", "New"], ["improved", "Improved"], ["fixed", "Fixed"]]) {
      const items = r[key];
      if (items.length) {
        any = true;
        lines.push(`### ${heading}`, ...items.map((i) => `- ${i}`), "");
      }
    }
    if (!any) lines.push("No user-facing changes: everything merged was internal (CI, deps, refactors).", "");
    lines.push("## Risky changes (for reviewers)");
    if (r.risks.length) {
      for (const k of r.risks.slice(0, MAX_RISKS_SHOWN)) lines.push(`- [${k.ref}](${k.url}) ${k.title}: ${k.reasons.join("; ")}`);
      if (r.risks.length > MAX_RISKS_SHOWN) lines.push(`- ...and ${r.risks.length - MAX_RISKS_SHOWN} more`);
    } else {
      lines.push("- Nothing flagged (no migrations, dependency bumps, auth files or big untested diffs).");
    }
  }
  lines.push("");
  lines.push(`_${r.changeCount} changes scanned, grouped from PR titles, ${totalSeconds.toFixed(1)}s._`);
  for (const n of r.notes) lines.push(`_Note: ${n}_`);
  return lines.join("\n").trim();
}
