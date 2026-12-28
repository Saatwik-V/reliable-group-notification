// Runs the demo's runner twice, once in Pyodide (the browser's Python) and once in CPython,
// for several settings, and requires byte-identical JSON. This is what makes
// "the browser runs the project's real code" a tested statement.
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..");
const runner = join(here, "..", "src", "demo_runner.py");

const cases = [
  ["simulate", { loss: 0.0, delay_min: 0.05, delay_max: 0.15, clients: 4, alerts: 8, spacing: 0.6, seed: 1, crash: false }],
  ["simulate", { loss: 0.3, delay_min: 0.05, delay_max: 0.15, clients: 4, alerts: 8, spacing: 0.6, seed: 3, crash: false }],
  ["simulate", { loss: 0.5, delay_min: 0.05, delay_max: 0.15, clients: 6, alerts: 10, spacing: 0.4, seed: 7, crash: false }],
  ["simulate", { loss: 0.2, delay_min: 0.05, delay_max: 0.15, clients: 4, alerts: 6, spacing: 0.6, seed: 2, crash: true }],
  ["simulate", { loss: 0.3, duplicate: 0.3, dedupe_off: true, initial_rto: 0.3, max_retries: 3, adaptive_rto: false, delay_min: 0.05, delay_max: 0.15, clients: 4, alerts: 8, spacing: 0.6, seed: 5, crash: false }],
  ["simulate", { loss: 0.4, max_retries: 0, delay_min: 0.05, delay_max: 0.15, clients: 3, alerts: 6, spacing: 0.6, seed: 9, crash: false }],
  ["sweep", { losses: [0, 0.1, 0.3, 0.5], seeds: 3, clients: 5, alerts: 20, spacing: 0.05, delay_min: 0.005, delay_max: 0.015 }],
];

const py = await loadPyodide();
for (const pkg of ["protocol", "server", "client", "netsim"]) {
  py.FS.mkdirTree(`/app/${pkg}`);
  for (const f of readdirSync(join(repo, pkg)).filter((n) => n.endsWith(".py"))) {
    py.FS.writeFile(`/app/${pkg}/${f}`, readFileSync(join(repo, pkg, f)));
  }
}
py.FS.writeFile("/app/demo_runner.py", readFileSync(runner));
py.runPython("import sys; sys.path.insert(0, '/app')");
const runner_mod = py.pyimport("demo_runner");

let failed = 0;
for (const [fn, params] of cases) {
  const inBrowser = runner_mod[fn](JSON.stringify(params));
  const inCpython = execFileSync(
    "python3",
    ["-c", `import sys; sys.path[:0] = [${JSON.stringify(repo)}, ${JSON.stringify(join(here, "..", "src"))}]; import demo_runner; print(demo_runner.${fn}(${JSON.stringify(JSON.stringify(params))}), end="")`],
    { encoding: "utf8", maxBuffer: 1 << 28 },
  );
  const same = inBrowser === inCpython;
  if (!same) failed++;
  const stats = JSON.parse(inBrowser);
  const summary = fn === "simulate" ? `reliable ${stats.reliable.stats.displayed}/${stats.reliable.stats.expected}, plain ${stats.naive.stats.displayed}/${stats.naive.stats.expected}` : `${stats.length} loss points`;
  console.log(`${same ? "ok  " : "FAIL"} ${fn} ${JSON.stringify(params).slice(0, 70)}  (${summary})`);
}
console.log(failed ? `${failed} mismatches` : `all ${cases.length} identical`);
process.exit(failed ? 1 : 0);
