// Runs Python (Pyodide) off the page's main thread. The Python it runs is this repository's own
// protocol/, server/, client/ and netsim/ packages, copied in unchanged by scripts/build.mjs.
importScripts(new URL("./pyodide/pyodide.js", self.location.href).href);

let runner = null;
const progress = (text) => postMessage({ type: "progress", text });

async function start() {
  const base = new URL("./", self.location.href).href;
  progress("Downloading Python, about 10 MB, once…");
  const py = await loadPyodide({ indexURL: base + "pyodide/" });
  const files = await (await fetch(base + "py/manifest.json")).json();
  for (const [i, name] of files.entries()) {
    progress(`Loading the project's Python files: ${i + 1} of ${files.length}`);
    const dir = name.includes("/") ? "/app/" + name.slice(0, name.lastIndexOf("/")) : "/app";
    py.FS.mkdirTree(dir);
    py.FS.writeFile("/app/" + name, await (await fetch(base + "py/" + name)).text());
  }
  py.runPython("import sys; sys.path.insert(0, '/app')");
  runner = py.pyimport("demo_runner");
  postMessage({ type: "ready", python: py.runPython("import sys; sys.version.split()[0]") });
}

onmessage = async (event) => {
  const { id, fn, params } = event.data;
  try {
    const out = runner[fn](fn === "run_code" ? params : JSON.stringify(params));
    postMessage({ type: "result", id, data: JSON.parse(out) });
  } catch (err) {
    postMessage({ type: "error", id, message: String(err) });
  }
};

start().catch((err) => postMessage({ type: "fatal", message: String(err) }));
