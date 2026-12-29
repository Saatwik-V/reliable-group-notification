# UDP Alerts, in the browser

A page that runs this repository's real protocol code in the browser and lets you drag the packet loss.

- `src/` is the page, with no framework and no dependency besides Pyodide. `app.js` holds the state and controls and the six-section frame (`ui/chrome.js`: tabs, Back/Next, arrow keys, the guided tour), `race.js` draws the two panels, and `story.js` (one alert, the crashed client), `wire.js` (datagrams and bytes) and `proof.js` (loss rates, evidence) load after the first result. `worker.js` runs Python. Design notes: [`../docs/WEB-DEMO-DESIGN.md`](../docs/WEB-DEMO-DESIGN.md).
- `src/demo_runner.py` is a thin driver around `netsim.scenario.run_scenario`. It logs each datagram so the page can animate it.
- `scripts/build.mjs` copies `protocol/`, `server/`, `client/` and `netsim/` from the repository root into `dist/py/` **unchanged**, and the Pyodide runtime (from the `pyodide` npm package, no CDN) into `dist/pyodide/`.
- `tests/page-structure.mjs` checks that every element the scripts look up exists once in the page and that the sections in the page and in the frame agree.
- `tests/pyodide-matches-cpython.mjs` runs seven scenarios (including changed settings and duplicate suppression turned off) in Pyodide and in CPython and requires byte-identical JSON.
- `scripts/build.mjs` also writes `dist/py/build.json` with the commit, so the page can show which commit it was built from next to the SHA-256 of every loaded file.

The network is the project's simulator (independent random loss, 50 to 150 ms delay, virtual time), not a real network.

```bash
cd web
npm ci
npm test          # Pyodide output must equal CPython output
npm run build     # writes dist/
python3 -m http.server -d dist 8000
```

Deploy: any static host. On Vercel (Hobby, free): root directory `web`, the settings in `vercel.json` apply.
