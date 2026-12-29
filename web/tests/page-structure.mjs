// The page's markup and scripts must agree: every element a script looks up by id exists exactly once,
// and every section the frame knows about has a <section id="st-..."> to show.
import { readFileSync, readdirSync } from "node:fs";
import assert from "node:assert/strict";

const src = new URL("../src/", import.meta.url);
const html = readFileSync(new URL("index.html", src), "utf8");
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]);
const dup = ids.filter((v, i) => ids.indexOf(v) !== i);
assert.deepEqual(dup, [], `duplicate ids: ${dup}`);

const scripts = ["app.js", "race.js", "story.js", "wire.js", "proof.js"];
const wanted = new Set();
const made = new Set(); // ids a script writes into the page itself
for (const f of scripts) {
  const text = readFileSync(new URL(f, src), "utf8");
  for (const m of text.matchAll(/\$\("([A-Za-z][\w-]*)"\)/g)) wanted.add(m[1]);
  for (const m of text.matchAll(/\bid="([^"]+)"/g)) made.add(m[1]);
  for (const m of text.matchAll(/getElementById\("([^"]+)"\)/g)) wanted.add(m[1]);
}
const missing = [...wanted].filter((i) => !ids.includes(i) && !made.has(i));
assert.deepEqual(missing, [], `scripts look up ids that the page does not have: ${missing}`);

const app = readFileSync(new URL("app.js", src), "utf8");
const stages = [...app.matchAll(/\{ id: "(\w+)", label: "[^"]+" \}/g)].map((m) => m[1]);
assert.ok(stages.length >= 6, "the frame lists the sections");
for (const s of stages) assert.ok(ids.includes("st-" + s), `no <section id="st-${s}">`);
const sections = [...html.matchAll(/<section class="stage" id="st-(\w+)"/g)].map((m) => m[1]);
assert.deepEqual(sections, stages, "sections in the page and in the frame, in the same order");

assert.ok(readdirSync(new URL("ui/", src)).includes("chrome.js"));
console.log(`page structure ok: ${ids.length} ids, ${stages.length} sections`);
