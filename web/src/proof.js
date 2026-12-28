// Beats 5 and 6: every loss rate, computed here; and the evidence behind each claim.
import { $, call, reduceMotion } from "./app.js";

// ---- the sweep: starts when it comes into view, one loss rate at a time --------------------------
const LOSSES = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6];
const rows = [];
function drawChart() {
  const svg = $("chart");
  const w = svg.clientWidth || 320, h = 300;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  const x = (l) => 46 + (l / 0.6) * (w - 62), y = (v) => 250 - v * 228;
  const text = (tx, ty, body, extra) => `<text x="${tx}" y="${ty}" ${extra}>${body}</text>`;
  let s = "";
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    s += `<line x1="46" x2="${w - 16}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(255,255,255,.18)"/>` + text(38, y(v) + 4, `${v * 100}%`, 'text-anchor="end"');
  }
  for (const l of LOSSES) s += text(x(l), 269, `${Math.round(l * 100)}%`, 'text-anchor="middle"');
  s += text((w + 30) / 2, 291, "packets lost on the link", 'text-anchor="middle"');
  for (const [key, color, label] of [["naive", "#ffd84a", "plain UDP"], ["reliable", "#ffffff", "UDP Alerts"]]) {
    if (!rows.length) continue;
    s += `<polyline points="${rows.map((r) => `${x(r.loss)},${y(r[key])}`).join(" ")}" fill="none" stroke="${color}" stroke-width="3"/>`;
    for (const r of rows) s += `<circle cx="${x(r.loss)}" cy="${y(r[key])}" r="4" fill="${color}"/>`;
    const end = rows[rows.length - 1];
    s += text(Math.max(100, x(end.loss) - 6), y(end[key]) + (key === "naive" ? 22 : 24), label, `text-anchor="end" style="fill:${color};font-weight:700"`);
  }
  svg.innerHTML = s;
}
const fmtTime = (sec) => (sec == null ? "–" : sec < 1 ? Math.round(sec * 1000) + " ms" : sec.toFixed(2) + " s");

async function sweep() {
  const t0 = performance.now();
  for (const [i, loss] of LOSSES.entries()) {
    $("sweepStatus").textContent = `Computing ${Math.round(loss * 100)}% loss (${i + 1} of ${LOSSES.length})…`;
    const [row] = await call("sweep", { losses: [loss], seeds: 5, clients: 5, alerts: 30, spacing: 0.05, delay_min: 0.005, delay_max: 0.015 });
    rows.push(row);
    drawChart();
  }
  $("sweepStatus").textContent = `Computed in this browser in ${((performance.now() - t0) / 1000).toFixed(1)} s.`;
  $("sweepTable").querySelector("tbody").innerHTML = rows.map((r) => `<tr><td>${Math.round(r.loss * 100)}%</td><td>${(r.naive * 100).toFixed(1)}%</td><td>${(r.reliable * 100).toFixed(1)}%</td><td>${fmtTime(r.reliable_latency)}</td></tr>`).join("");
}
const starter = new IntersectionObserver(([e]) => {
  if (!e.isIntersecting) return;
  starter.disconnect();
  sweep().catch((err) => { $("sweepStatus").textContent = "The sweep failed: " + err.message; });
}, { threshold: 0.4 });
starter.observe($("chart"));
new ResizeObserver(drawChart).observe($("chart"));

// ---- the proof tiles ----------------------------------------------------------------------------
// A tile grows into its evidence; where the browser supports it, the others glide out of the way.
for (const summary of document.querySelectorAll(".tile > summary")) {
  summary.addEventListener("click", (e) => {
    if (reduceMotion || !document.startViewTransition) return;
    e.preventDefault();
    const tile = summary.parentElement;
    document.startViewTransition(() => { tile.open = !tile.open; });
  });
}

const SOURCE_REPO = "Saatwik-V/reliable-group-notification";
const toHex = (arr) => Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");

// ---- what is loaded: files, sizes, hashes ---------------------------------------------------------
async function fingerprint() {
  try {
    const files = await (await fetch("py/manifest.json")).json();
    const build = await (await fetch("py/build.json")).json().catch(() => ({}));
    const rows = [];
    for (const name of files) {
      const buf = await (await fetch("py/" + name)).arrayBuffer();
      const digest = toHex(new Uint8Array(await crypto.subtle.digest("SHA-256", buf)));
      const text = new TextDecoder().decode(buf);
      const lines = text.split("\n").length - (text.endsWith("\n") ? 1 : 0);
      const ref = build.commit || "main";
      const path = name === "demo_runner.py" ? "web/src/demo_runner.py" : name;
      rows.push(`<tr><td><a href="https://github.com/${build.repo || SOURCE_REPO}/blob/${ref}/${path}">${name}</a></td><td>${lines}</td><td title="${digest}">${digest.slice(0, 16)}…${digest.slice(-8)}</td></tr>`);
    }
    $("fpCount").textContent = files.length;
    $("fpTable").querySelector("tbody").innerHTML = rows.join("");
    $("fpHead").innerHTML = build.commit
      ? `${files.length} Python files, built from commit <a href="https://github.com/${build.repo}/commit/${build.commit}"><code>${build.commit.slice(0, 7)}</code></a>. Hover a hash for the full value.`
      : `${files.length} Python files. Hover a hash for the full value.`;
  } catch (err) {
    $("fpHead").textContent = "Could not read the file list: " + err;
  }
}
fingerprint();

// ---- the Python prompt ----------------------------------------------------------------------------
const PRESETS = {
  source: `import inspect\nfrom server.reliability import ReliableSender\n\n# the method the server calls whenever a retransmission timer may have expired\nprint(inspect.getsource(ReliableSender.tick))`,
  decode: `from protocol.packet_format import Packet, PacketType, Priority, decode\n\nwire = Packet(PacketType.ALERT, seq=7, priority=Priority.HIGH, session=1234, payload=b"fire drill").encode()\nprint(wire.hex())\nprint(decode(wire))\n\nbad = bytearray(wire)\nbad[16] ^= 1          # flip one bit of the payload\ntry:\n    decode(bytes(bad))\nexcept Exception as e:\n    print("rejected:", e)`,
  scenario: `from netsim.conditions import NetworkConditions\nfrom netsim.scenario import run_scenario\n\nfor mode in ("naive", "reliable"):\n    r = run_scenario(n_clients=5, n_alerts=20, mode=mode, seed=1, spacing=0.1,\n                     conditions=NetworkConditions(loss=0.4, delay_min=0.02, delay_max=0.06))\n    print(f"{mode:9} shown {r.displayed_deliveries}/{r.expected_deliveries}  datagrams {r.net.sent}")`,
};
$("code").value = PRESETS.source;
for (const b of document.querySelectorAll("[data-preset]")) b.onclick = () => { $("code").value = PRESETS[b.dataset.preset]; $("codeOut").textContent = ""; };
$("runCode").onclick = async () => {
  const btn = $("runCode");
  btn.disabled = true;
  $("runStatus").textContent = "running…";
  const slow = setTimeout(() => { $("runStatus").textContent = "still running; reload the page to stop it"; }, 15000);
  const t0 = performance.now();
  try {
    const r = await call("run_code", $("code").value);
    $("codeOut").textContent = (r.out + (r.error ? "\n" + r.error : "")).trim() || "(no output)";
    $("runStatus").textContent = `ran in ${Math.round(performance.now() - t0)} ms`;
  } catch (err) {
    $("codeOut").textContent = String(err);
    $("runStatus").textContent = "";
  } finally {
    clearTimeout(slow);
    btn.disabled = false;
  }
};

