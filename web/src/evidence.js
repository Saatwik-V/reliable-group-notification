// The sections below the first screen. Loaded after the first result, so they never delay the race.
import { $, call } from "./app.js";

// ---- the sweep ---------------------------------------------------------------------------------
const LOSSES = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6];
function drawChart(rows) {
  const svg = $("chart");
  const x = (l) => 64 + (l / 0.6) * 540, y = (v) => 262 - v * 232;
  let s = "";
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    s += `<line x1="64" x2="604" y1="${y(v)}" y2="${y(v)}" stroke="#d6daf2"/><text x="54" y="${y(v) + 4}" text-anchor="end" fill="#5a6094" font-size="11" font-family="ui-monospace,monospace">${Math.round(v * 100)}%</text>`;
  }
  for (const l of LOSSES) s += `<text x="${x(l)}" y="279" text-anchor="middle" fill="#5a6094" font-size="11" font-family="ui-monospace,monospace">${Math.round(l * 100)}%</text>`;
  s += `<text x="334" y="298" text-anchor="middle" fill="#5a6094" font-size="11">packets lost on the link</text>`;
  s += `<text x="14" y="146" transform="rotate(-90 14 146)" text-anchor="middle" fill="#5a6094" font-size="11">alerts shown</text>`;
  for (const [key, color, label] of [["naive", "#e2551a", "plain UDP"], ["reliable", "#1626d8", "UDP Alerts"]]) {
    if (!rows.length) continue;
    const pts = rows.map((r) => `${x(r.loss)},${y(r[key])}`).join(" ");
    s += `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2.5"/>`;
    for (const r of rows) s += `<circle cx="${x(r.loss)}" cy="${y(r[key])}" r="3.5" fill="${color}"/>`;
    const lastRow = rows[rows.length - 1];
    s += `<text x="${x(lastRow.loss) - 6}" y="${y(lastRow[key]) + (key === "naive" ? 20 : -10)}" text-anchor="end" fill="${color}" font-size="12" font-weight="600">${label}</text>`;
  }
  svg.innerHTML = s;
}
function fmtTime(sec) { return sec == null ? "–" : sec < 1 ? Math.round(sec * 1000) + " ms" : sec.toFixed(2) + " s"; }
$("sweepBtn").onclick = async () => {
  const btn = $("sweepBtn");
  btn.disabled = true;
  const rows = [];
  drawChart(rows);
  $("sweepTable").hidden = true;
  const t0 = performance.now();
  for (const [i, loss] of LOSSES.entries()) {
    $("sweepStatus").textContent = `loss ${Math.round(loss * 100)}% (${i + 1} of ${LOSSES.length})…`;
    const [row] = await call("sweep", { losses: [loss], seeds: 5, clients: 5, alerts: 30, spacing: 0.05, delay_min: 0.005, delay_max: 0.015 });
    rows.push(row);
    drawChart(rows);
  }
  $("sweepStatus").textContent = `done in ${((performance.now() - t0) / 1000).toFixed(1)} s, in this browser`;
  const body = $("sweepTable").querySelector("tbody");
  body.innerHTML = rows.map((r) => `<tr><td>${Math.round(r.loss * 100)}%</td><td>${(r.naive * 100).toFixed(1)}%</td><td>${(r.reliable * 100).toFixed(1)}%</td><td>${fmtTime(r.reliable_latency)}</td></tr>`).join("");
  $("sweepTable").hidden = false;
  btn.disabled = false;
};
drawChart([]);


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
      rows.push(`<tr><td><a href="https://github.com/${build.repo || "Saatwik-V/reliable-group-notification"}/blob/${ref}/${path}">${name}</a></td><td>${lines}</td><td title="${digest}">${digest.slice(0, 16)}…${digest.slice(-8)}</td></tr>`);
    }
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

