// The sections below the first screen. Loaded after the first result, so they never delay the race.
import { $, call, onResult, onTime, state } from "./app.js";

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


// ---- the wire log and the packet inspector --------------------------------------------------------
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
  return t;
})();
function crc32(bytes) { let c = 0xffffffff; for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
const hexBytes = (h) => Uint8Array.from(h.match(/../g), (x) => parseInt(x, 16));
const toHex = (arr) => Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
const num = (arr) => arr.reduce((a, b) => a * 256 + b, 0);
const SOURCE = "https://github.com/Saatwik-V/reliable-group-notification/blob/main/";

let wireRows = [];
let wireCount = -1;
function describe(p) {
  const who = "C" + (p.client + 1);
  const arrow = p.dir === "down" ? `server → ${who}` : `${who} → server`;
  let what = p.kind === "alert" ? `ALERT #${p.seq}` : `ACK #${p.seq}`;
  if (p.retry) what += ` · resend ${p.send_no - 1} after ${p.since_prev.toFixed(3)} s`;
  return { arrow, what };
}
function renderWire() {
  const list = $("wireList");
  const data = state.result[$("wireMode").value];
  list.innerHTML = "";
  wireRows = data.packets.map((p) => {
    const { arrow, what } = describe(p);
    const li = document.createElement("li");
    li.tabIndex = 0;
    li.className = p.lost ? "lost" : p.retry ? "retry" : p.kind;
    li.innerHTML = `<span class="tm">${p.t.toFixed(3)}s</span><span class="ar">${arrow}</span><span class="wt">${what}</span><span class="st">${p.lost ? "lost" : "arrived"}</span>`;
    li.onclick = () => openPacket(p, li);
    li.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openPacket(p, li); } };
    list.appendChild(li);
    return { li, t: p.t };
  });
  wireCount = -1;
  $("inspector").innerHTML = '<p class="hint">Pick a datagram to decode it.</p>';
}
function updateWire(t) {
  if (!wireRows.length) return;
  let n = 0;
  for (const r of wireRows) { const on = r.t <= t; r.li.classList.toggle("future", !on); if (on) n++; }
  if (n !== wireCount) {
    wireCount = n;
    if ($("wireFollow").checked && state.playing && n > 0) {
      // scroll the list itself, never the page
      const list = $("wireList"), li = wireRows[n - 1].li;
      list.scrollTop = Math.max(0, li.offsetTop - list.clientHeight + li.offsetHeight + 4);
    }
  }
}
$("wireMode").onchange = () => state.result && renderWire();

function segments(bytes) {
  const n = bytes.length;
  return [
    ["magic", 0, 2], ["ver", 2, 3], ["type", 3, 4], ["prio", 4, 5], ["session", 5, 9], ["seq", 9, 13], ["length", 13, 15],
    ["payload", 15, n - 4], ["crc32", n - 4, n],
  ].filter(([, a, b]) => b > a);
}
function openPacket(p, li) {
  for (const r of wireRows) r.li.classList.remove("sel");
  li.classList.add("sel");
  const bytes = hexBytes(p.hex);
  const body = bytes.slice(0, bytes.length - 4);
  const crcWire = num(Array.from(bytes.slice(bytes.length - 4)));
  const crcMine = crc32(body);
  const segs = segments(bytes);
  const hexHtml = segs.map(([name, a, b]) => `<span class="seg s-${name}" title="${name}">${toHex(bytes.slice(a, b)).match(/../g).join(" ")}</span>`).join(" ");
  const field = (k, v) => `<tr><th>${k}</th><td>${v}</td></tr>`;
  $("inspector").innerHTML = `
    <h3>${p.kind === "alert" ? "ALERT" : "ACK"} #${p.seq}, ${p.dir === "down" ? "server to C" : "C"}${p.client + 1}${p.dir === "down" ? "" : " to server"}</h3>
    <p class="bytes mono">${hexHtml}</p>
    <table class="fields mono">
      ${field("magic", "“UA”")}${field("type", `${p.type}`)}${field("priority", p.priority)}${field("session", p.session)}${field("sequence", p.seq)}
      ${p.kind === "alert" ? field("payload", JSON.stringify(p.text)) : ""}
      ${field("size", bytes.length + " bytes, sent at " + p.t.toFixed(3) + " s")}
      ${field("fate", p.lost ? "dropped by the network" : "arrives at " + p.arrive.map((a) => a.toFixed(3)).join(" s and ") + " s")}
      ${p.retry ? field("why again", `no ACK ${p.since_prev.toFixed(3)} s after the previous send, so this is send ${p.send_no} (the timer comes from server/reliability.py)`) : ""}
      ${field("CRC-32", `<b>${crcWire === crcMine ? "matches" : "MISMATCH"}</b>: in the packet 0x${crcWire.toString(16).padStart(8, "0")}, recomputed here in JavaScript 0x${crcMine.toString(16).padStart(8, "0")}`)}
    </table>
    <p class="links"><a href="${SOURCE}protocol/packet_format.py">packet layout: protocol/packet_format.py</a></p>
    <button id="flipBit" type="button">Flip one bit and ask the real decoder</button>
    <pre id="flipOut" class="mono" aria-live="polite"></pre>`;
  $("flipBit").onclick = async () => {
    const code = `from protocol.packet_format import decode\nwire = bytearray.fromhex("${p.hex}")\nprint("before:", decode(bytes(wire)))\nwire[12] ^= 1   # one bit of the sequence number\ntry:\n    print("after: ", decode(bytes(wire)))\nexcept Exception as e:\n    print("after:  rejected,", type(e).__name__ + ":", e)`;
    $("flipOut").textContent = "…";
    const r = await call("run_code", code);
    $("flipOut").textContent = (r.out + r.error).trim();
  };
}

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

onResult(renderWire);
onTime(updateWire);
