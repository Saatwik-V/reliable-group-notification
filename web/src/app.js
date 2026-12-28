// UDP Alerts in the browser. Python runs in worker.js; this file draws what it reports.
const $ = (id) => document.getElementById(id);
// Drawn on the cobalt hero: white is delivered, yellow is an alert, orange is a resend or a loss, cyan is an acknowledgement.
const C = { alert: "#ffd84a", retry: "#ff7a3d", ack: "#9fe8ff", ink: "#1626d8", white: "#ffffff", dim: "rgba(255,255,255,.62)", line: "rgba(255,255,255,.26)", node: "rgba(255,255,255,.1)", nodeEdge: "rgba(255,255,255,.9)" };
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---- talking to the Python worker ------------------------------------------------------------
const worker = new Worker("worker.js");
const pending = new Map();
let nextId = 1;
let markReady;
const ready = new Promise((r) => (markReady = r));
const loading = $("loading");
function fail(message) {
  loading.hidden = false;
  loading.classList.add("error");
  loading.textContent = "Could not start Python in this browser: " + message;
}
worker.onmessage = ({ data }) => {
  if (data.type === "ready") {
    loading.hidden = true;
    $("pyv").textContent = ", Python " + data.python;
    markReady();
  } else if (data.type === "result") {
    pending.get(data.id)?.resolve(data.data);
    pending.delete(data.id);
  } else if (data.type === "error") {
    pending.get(data.id)?.reject(new Error(data.message));
    pending.delete(data.id);
  } else if (data.type === "fatal") {
    fail(data.message);
  }
};
worker.onerror = (e) => fail(e.message || "worker error");
async function call(fn, params) {
  await ready;
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, fn, params });
  });
}

// ---- state -------------------------------------------------------------------------------------
const ALERTS = 8;
let seed = 3;
let result = null;
let T = 0;
let end = 1;
let playing = false;
let requestCount = 0;
let finishedShown = false;

const stages = {
  naive: { canvas: $("cNaive"), score: $("nNaive"), facts: $("fNaive") },
  reliable: { canvas: $("cReliable"), score: $("nReliable"), facts: $("fReliable") },
};
const W = 560;
const ROW = 40;

function params() {
  return {
    loss: Number($("loss").value) / 100,
    delay_min: 0.05,
    delay_max: 0.15,
    clients: Number($("clients").value),
    alerts: ALERTS,
    spacing: 0.6,
    seed,
    crash: $("crash").checked,
    initial_rto: Number($("rto").value),
    max_retries: Number($("retries").value),
    adaptive_rto: $("adaptive").checked,
    duplicate: Number($("dup").value) / 100,
    dedupe_off: $("dedupeOff").checked,
  };
}

let debounce;
function rerun() {
  clearTimeout(debounce);
  debounce = setTimeout(async () => {
    const mine = ++requestCount;
    const data = await call("simulate", params());
    if (mine !== requestCount) return;
    setResult(data);
  }, 120);
}

function setResult(data) {
  result = data;
  const n = data.params.clients;
  for (const key of Object.keys(stages)) {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const cv = stages[key].canvas;
    const h = 28 + n * ROW;
    cv.width = W * dpr;
    cv.height = h * dpr;
    cv.dataset.h = h;
    cv.dataset.dpr = dpr;
  }
  end = Math.max(data.naive.stats.duration, data.reliable.stats.duration) + 1.2;
  finishedShown = false;
  T = reduceMotion ? end : 0;
  playing = !reduceMotion;
  $("verdict").innerHTML = "";
  renderWire();
  frame(performance.now(), true);
  last = performance.now();
  requestAnimationFrame(loop);
}

// ---- drawing -----------------------------------------------------------------------------------
function geometry(n) {
  const sy = 28 + (n * ROW) / 2;
  return { sx: 58, sy, cx: 290, cy: (i) => 28 + i * ROW + ROW / 2, chip0: 322 };
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawStage(key, data, t) {
  const cv = stages[key].canvas;
  const ctx = cv.getContext("2d");
  const dpr = Number(cv.dataset.dpr), h = Number(cv.dataset.h);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, h);
  const n = result.params.clients, g = geometry(n);
  const crash = result.params.crash;

  // links
  ctx.lineWidth = 1;
  for (let i = 0; i < n; i++) {
    ctx.strokeStyle = crash && i === n - 1 ? "rgba(255,122,61,.55)" : C.line;
    ctx.setLineDash(crash && i === n - 1 ? [4, 5] : []);
    ctx.beginPath();
    ctx.moveTo(g.sx + 34, g.sy);
    ctx.lineTo(g.cx - 16, g.cy(i));
    ctx.stroke();
  }
  ctx.setLineDash([]);

  // server
  ctx.fillStyle = C.node;
  ctx.strokeStyle = C.nodeEdge;
  ctx.lineWidth = 1.5;
  roundRect(ctx, g.sx - 34, g.sy - 26, 68, 52, 9);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = C.white;
  ctx.font = "600 13px 'Bricolage Grotesque', system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("server", g.sx, g.sy);

  const shownAt = new Map(data.shown.filter((s) => !s.repeat).map((s) => [s.client + ":" + s.seq, s.t]));
  const repeats = new Map();
  for (const s of data.shown) if (s.repeat && s.t <= t) repeats.set(s.client + ":" + s.seq, (repeats.get(s.client + ":" + s.seq) || 0) + 1);
  const gaveAt = new Map(data.gave_up.map((s) => [s.client + ":" + s.seq, s.t]));
  const stageEnd = data.stats.duration + 0.4;

  for (let i = 0; i < n; i++) {
    const y = g.cy(i), dead = crash && i === n - 1;
    ctx.fillStyle = C.node;
    ctx.strokeStyle = dead ? C.retry : C.nodeEdge;
    ctx.setLineDash(dead ? [3, 3] : []);
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(g.cx, y, 15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = dead ? C.retry : C.white;
    ctx.font = "600 12px 'Bricolage Grotesque', system-ui, sans-serif";
    ctx.fillText(dead ? "✕" : "C" + (i + 1), g.cx, y + 0.5);
    if (dead) {
      ctx.fillStyle = C.dim;
      ctx.font = "11px 'Bricolage Grotesque', system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText("crashed", g.chip0, y - 18);
      ctx.textAlign = "center";
    }
    // one chip per alert
    for (let s = 1; s <= result.params.alerts; s++) {
      const x = g.chip0 + (s - 1) * 28 - 0, k = i + ":" + s;
      const submitted = (data.sent_at[String(s)] ?? Infinity) <= t;
      const shownT = shownAt.get(k), gaveT = gaveAt.get(k);
      ctx.lineWidth = 1.5;
      if (shownT !== undefined && shownT <= t) {
        ctx.fillStyle = C.white;
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.fillStyle = C.ink;
        ctx.font = "600 10px ui-monospace, monospace";
        ctx.fillText(String(s), x + 11, y + 0.5);
        const again = repeats.get(k);
        if (again) {
          ctx.fillStyle = C.retry;
          roundRect(ctx, x + 9, y - 14, 17, 11, 3);
          ctx.fill();
          ctx.fillStyle = "#2a0d08";
          ctx.font = "700 9px ui-monospace, monospace";
          ctx.fillText("×" + (again + 1), x + 17.5, y - 8);
        }
        const age = t - shownT;
        if (age < 0.35) {
          ctx.strokeStyle = `rgba(255,255,255,${0.8 * (1 - age / 0.35)})`;
          roundRect(ctx, x - 3 - age * 14, y - 11 - age * 14, 28 + age * 28, 22 + age * 28, 7);
          ctx.stroke();
        }
      } else if (gaveT !== undefined && gaveT <= t) {
        ctx.strokeStyle = C.retry;
        ctx.fillStyle = "rgba(255,122,61,.3)";
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = C.retry;
        ctx.font = "600 10px ui-monospace, monospace";
        ctx.fillText("✕", x + 11, y + 0.5);
      } else if (t >= stageEnd && submitted) {
        ctx.strokeStyle = C.retry;
        ctx.fillStyle = "rgba(255,122,61,.14)";
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = C.retry;
        ctx.font = "10px ui-monospace, monospace";
        ctx.fillText(String(s), x + 11, y + 0.5);
      } else {
        ctx.strokeStyle = submitted ? "rgba(255,255,255,.55)" : "rgba(255,255,255,.2)";
        ctx.setLineDash(submitted ? [] : [2, 3]);
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = submitted ? C.dim : "rgba(255,255,255,.32)";
        ctx.font = "10px ui-monospace, monospace";
        ctx.fillText(String(s), x + 11, y + 0.5);
      }
    }
  }

  // packets in flight
  for (const p of data.packets) {
    if (p.t > t) break;
    const y0 = g.cy(p.client), jitter = ((p.seq % 3) - 1) * 3;
    const from = p.dir === "down" ? [g.sx + 34, g.sy] : [g.cx - 16, y0];
    const to = p.dir === "down" ? [g.cx - 16, y0] : [g.sx + 34, g.sy];
    const color = p.kind === "ack" ? C.ack : p.retry ? C.retry : C.alert;
    const at = (f) => [from[0] + (to[0] - from[0]) * f, from[1] + (to[1] - from[1]) * f + jitter];
    if (p.lost) {
      const fly = 0.06, burst = 0.45, age = t - p.t;
      if (age > fly + burst) continue;
      if (age <= fly) {
        const [x, y] = at((age / fly) * 0.5);
        dot(ctx, x, y, color, 1);
      } else {
        const [x, y] = at(0.5), b = (age - fly) / burst;
        ctx.strokeStyle = `rgba(255,122,61,${1 - b})`;
        ctx.lineWidth = 2;
        const r = 4 + b * 6;
        ctx.beginPath();
        ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r);
        ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r);
        ctx.stroke();
      }
    } else {
      const arrive = p.arrive[0];
      if (t > arrive + 0.05) continue;
      const f = Math.min(1, (t - p.t) / Math.max(0.001, arrive - p.t));
      const [x, y] = at(f);
      dot(ctx, x, y, color, 1, p.retry);
    }
  }
}

function dot(ctx, x, y, color, alpha, ring) {
  ctx.globalAlpha = alpha;
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, 4.5, 0, Math.PI * 2);
  ctx.fill();
  if (ring) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x, y, 8, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

function counters(key, data, t) {
  const st = stages[key];
  const shown = data.shown.filter((s) => s.t <= t && !s.repeat).length;
  const twice = data.shown.filter((s) => s.t <= t && s.repeat).length;
  let sent = 0, lost = 0, retries = 0;
  for (const p of data.packets) {
    if (p.t > t) break;
    sent++;
    if (p.lost) lost++;
    if (p.retry) retries++;
  }
  st.score.textContent = `${shown} / ${data.stats.expected}`;
  const gave = data.gave_up.filter((s) => s.t <= t).length;
  st.facts.textContent =
    `${sent} datagrams · ${lost} lost` +
    (key === "reliable" ? ` · ${retries} resent` : "") +
    (gave ? ` · ${gave} reported undeliverable` : "") +
    (twice ? ` · ${twice} shown twice` : "");
}

function verdict() {
  const n = result.naive.stats, r = result.reliable.stats, p = result.params;
  const total = n.expected;
  let html;
  if (p.loss === 0 && !p.crash) {
    html = `On a perfect link both show all ${total} alerts. UDP Alerts spends ${r.datagrams - n.datagrams} more datagrams on acknowledgements. Now drag the loss up.`;
  } else {
    html = `Plain UDP showed <span class="gold">${n.displayed} of ${total}</span> and never knew which were missing. UDP Alerts showed <b>${r.displayed} of ${total}</b>`;
    if (r.reported_failed) html += `, and reported the ${r.reported_failed} it could not deliver to the crashed client`;
    html += `, using ${r.datagrams} datagrams (${r.retransmissions} resends) against ${n.datagrams}.`;
  }
  const twice = n.repeat_shows + r.repeat_shows;
  if (twice) html += ` With duplicate suppression off, ${n.repeat_shows} alerts were shown twice by plain UDP and ${r.repeat_shows} by UDP Alerts.`;
  $("verdict").innerHTML = html;
}

function frame(now, force) {
  if (!result) return;
  drawStage("naive", result.naive, T);
  drawStage("reliable", result.reliable, T);
  counters("naive", result.naive, T);
  counters("reliable", result.reliable, T);
  $("scrub").value = String(Math.round((T / end) * 1000));
  $("clock").textContent = `${T.toFixed(1)} s`;
  updateWire(T);
  $("play").textContent = playing ? "Pause" : "Play";
  $("play").setAttribute("aria-label", playing ? "Pause" : "Play");
  if (T >= end - 1e-9) {
    if (!finishedShown) { verdict(); finishedShown = true; }
  } else {
    finishedShown = false;
  }
}

let last = 0;
function loop(now) {
  if (!result) return;
  if (playing) {
    T = Math.min(end, T + ((now - last) / 1000) * Number($("speed").value));
    if (T >= end) playing = false;
    frame(now);
  }
  last = now;
  if (playing) requestAnimationFrame(loop);
}

// ---- controls ----------------------------------------------------------------------------------
$("loss").oninput = () => { $("lossOut").textContent = $("loss").value + "%"; rerun(); };
$("clients").onchange = rerun;
$("crash").onchange = () => { if ($("crash").checked) $("speed").value = "4"; else $("speed").value = "1"; rerun(); };
$("roll").onclick = () => { seed = Math.floor(Math.random() * 1e6); rerun(); };
$("play").onclick = () => {
  if (T >= end) T = 0;
  playing = !playing;
  last = performance.now();
  frame(last);
  if (playing) requestAnimationFrame(loop);
};
$("restart").onclick = () => { T = 0; playing = true; last = performance.now(); finishedShown = false; $("verdict").innerHTML = ""; frame(last); requestAnimationFrame(loop); };
$("scrub").oninput = () => { T = (Number($("scrub").value) / 1000) * end; playing = false; finishedShown = false; $("verdict").innerHTML = ""; frame(performance.now()); };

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


// ---- the protocol's own settings -----------------------------------------------------------------
function cfgText() {
  const p = params();
  return `ReliabilityConfig(initial_rto=${p.initial_rto}, max_retries=${p.max_retries}, adaptive_rto=${p.adaptive_rto ? "True" : "False"})` +
    `\nNetworkConditions(loss=${p.loss}, duplicate=${p.duplicate}, delay_min=${p.delay_min}, delay_max=${p.delay_max})` +
    (p.dedupe_off ? "\nDedupeWindow.add = lambda self, seq: True   # the break" : "");
}
function knobsChanged() {
  $("rtoOut").textContent = Number($("rto").value).toFixed(1) + " s";
  $("retriesOut").textContent = $("retries").value;
  $("dupOut").textContent = $("dup").value + "%";
  $("breakNote").hidden = !$("dedupeOff").checked;
  $("cfgLine").textContent = cfgText();
  rerun();
}
for (const id of ["rto", "retries", "dup"]) $(id).oninput = knobsChanged;
for (const id of ["adaptive", "dedupeOff"]) $(id).onchange = knobsChanged;
$("knobReset").onclick = () => {
  $("rto").value = "0.5"; $("retries").value = "6"; $("dup").value = "0";
  $("adaptive").checked = true; $("dedupeOff").checked = false;
  knobsChanged();
};
$("loss").addEventListener("input", () => { $("cfgLine").textContent = cfgText(); });
$("cfgLine").textContent = cfgText();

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
  const data = result[$("wireMode").value];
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
    if ($("wireFollow").checked && playing && n > 0) {
      // scroll the list itself, never the page
      const list = $("wireList"), li = wireRows[n - 1].li;
      list.scrollTop = Math.max(0, li.offsetTop - list.clientHeight + li.offsetHeight + 4);
    }
  }
}
$("wireMode").onchange = () => result && renderWire();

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

window.__demo = { state: () => ({ T, end, playing, result }), call };
rerun();
