# UDP Alerts, in the browser

A page that runs this repository's real protocol code in the browser and lets you drag the packet loss.

- `src/` is the page (HTML, CSS, canvas animation) and a Web Worker that runs Python.
- `src/demo_runner.py` is a thin driver around `netsim.scenario.run_scenario`. It logs each datagram so the page can animate it.
- `scripts/build.mjs` copies `protocol/`, `server/`, `client/` and `netsim/` from the repository root into `dist/py/` **unchanged**, and the Pyodide runtime (from the `pyodide` npm package, no CDN) into `dist/pyodide/`.
- `tests/pyodide-matches-cpython.mjs` runs the same scenarios in Pyodide and in CPython and requires byte-identical JSON.

The network is the project's simulator (independent random loss, 50 to 150 ms delay, virtual time), not a real network.

```bash
cd web
npm ci
npm test          # Pyodide output must equal CPython output
npm run build     # writes dist/
python3 -m http.server -d dist 8000
```

Deploy: any static host. On Vercel (Hobby, free): root directory `web`, the settings in `vercel.json` apply.
