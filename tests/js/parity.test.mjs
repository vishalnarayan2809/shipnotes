// The browser demo must answer exactly like the Python agent's rule path.
// Regenerate fixtures with: PYTHONPATH=. python tests/js/make_fixtures.py
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as sn from "../../docs/assets/shipnotes.js";

const fx = JSON.parse(readFileSync(new URL("./fixtures.json", import.meta.url), "utf8"));

test("parseRequest matches request.py", () => {
  for (const r of fx.requests) {
    assert.deepEqual(sn.parseRequest(r.text), { repo: r.repo, days: r.days, clamped: r.clamped }, r.text);
  }
});

test("assess and classify match risk.py", () => {
  for (const c of fx.changes) {
    assert.deepEqual(sn.assess(c.change), c.assess, `assess ${c.change.title}`);
    assert.deepEqual(sn.classify(c.change), c.classify, `classify ${c.change.title}`);
  }
});

test("notes, risk order and markdown match service.render", () => {
  for (const g of fx.groups) {
    assert.deepEqual(sn.heuristicNotes(g.changes), g.notes);
    assert.deepEqual(sn.findRisks(g.changes), g.risks);
    const rep = sn.buildReport("o/r", 7, g.changes, ["a caveat"]);
    assert.equal(sn.renderMarkdown(rep, 0), g.markdown);
  }
});

test("plain matches risk.plain", () => {
  for (const p of fx.plain) assert.equal(sn.plain(...p.args), p.out, JSON.stringify(p.args));
});

test("github helpers", () => {
  const since = new Date("2026-12-13T00:00:00Z");
  const pulls = [
    { number: 1, merged_at: "2026-12-14T00:00:00Z" }, { number: 2, merged_at: null },
    { number: 3, merged_at: "2026-12-12T23:59:59Z" }, { number: 4, merged_at: "2026-12-19T00:00:00Z" },
  ];
  assert.deepEqual(sn.mergedInWindow(pulls, since).map((p) => p.number), [4, 1]);
  const titles = new Set(["Add thing"]);
  const c = (message, parents = 1) => ({ commit: { message }, parents: Array(parents).fill({}) });
  assert.equal(sn.isMergeOrPrCommit(c("Merge pull request #9 from x"), titles), true);
  assert.equal(sn.isMergeOrPrCommit(c("Squashed thing (#12)"), titles), true);
  assert.equal(sn.isMergeOrPrCommit(c("Add thing\n\nbody"), titles), true);
  assert.equal(sn.isMergeOrPrCommit(c("Two parents", 2), titles), true);
  assert.equal(sn.isMergeOrPrCommit(c("Plain commit"), titles), false);
  const cc = sn.commitChange({ sha: "abcdef1234", html_url: "h", commit: { message: "Title\n\nBody text", author: { name: "N" } }, author: null });
  assert.deepEqual([cc.ref, cc.title, cc.body, cc.author], ["abcdef1", "Title", "Body text", "N"]);
});
