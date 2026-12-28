// Builds the static site into web/dist:
//   - the page (src/)
//   - Pyodide (Python compiled to WebAssembly) from the npm package, so nothing is loaded from a CDN
//   - the project's own Python packages, copied unchanged from the repository root
import { cpSync, mkdirSync, readdirSync, writeFileSync, rmSync, existsSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const web = join(here, "..");
const repo = join(web, "..");
const dist = join(web, "dist");

rmSync(dist, { recursive: true, force: true });
mkdirSync(join(dist, "pyodide"), { recursive: true });
mkdirSync(join(dist, "py"), { recursive: true });

cpSync(join(web, "src"), dist, { recursive: true, filter: (p) => !p.endsWith("demo_runner.py") });
cpSync(join(web, "src", "demo_runner.py"), join(dist, "py", "demo_runner.py"));

for (const f of ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  cpSync(join(web, "node_modules", "pyodide", f), join(dist, "pyodide", f));
}

// The packages the simulation needs. __pycache__ and tests are left out.
const files = ["demo_runner.py"];
for (const pkg of ["protocol", "server", "client", "netsim"]) {
  mkdirSync(join(dist, "py", pkg), { recursive: true });
  for (const name of readdirSync(join(repo, pkg))) {
    if (!name.endsWith(".py")) continue;
    cpSync(join(repo, pkg, name), join(dist, "py", pkg, name));
    files.push(`${pkg}/${name}`);
  }
}
writeFileSync(join(dist, "py", "manifest.json"), JSON.stringify(files, null, 1));
let commit = process.env.VERCEL_GIT_COMMIT_SHA || "";
if (!commit) {
  try { commit = execFileSync("git", ["rev-parse", "HEAD"], { cwd: repo }).toString().trim(); } catch { commit = ""; }
}
writeFileSync(join(dist, "py", "build.json"), JSON.stringify({ commit, repo: "Saatwik-V/reliable-group-notification" }));
const size = (d) => readdirSync(d, { recursive: true }).reduce((n, f) => { const p = join(d, f); return n + (statSync(p).isFile() ? statSync(p).size : 0); }, 0);
console.log(`built ${files.length} Python files; dist is ${(size(dist) / 1e6).toFixed(1)} MB`);
