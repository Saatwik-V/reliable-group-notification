// UDP Alerts in the browser. Python runs in worker.js; this file draws what it reports.
const $ = (id) => document.getElementById(id);
const C = { gold: "#deb780", coral: "#e8745f", teal: "#6fc3c9", tealDeep: "#1f6f78", ice: "#eef1f6", mute: "#a3adbd", line: "#22304a", panel: "#0d1623", node: "#13233a" };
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
const ROW = 54;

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
    ctx.strokeStyle = crash && i === n - 1 ? "rgba(232,116,95,.35)" : C.line;
    ctx.setLineDash(crash && i === n - 1 ? [4, 5] : []);
    ctx.beginPath();
    ctx.moveTo(g.sx + 34, g.sy);
    ctx.lineTo(g.cx - 16, g.cy(i));
    ctx.stroke();
  }
  ctx.setLineDash([]);

  // server
  ctx.fillStyle = C.node;
  ctx.strokeStyle = C.tealDeep;
  roundRect(ctx, g.sx - 34, g.sy - 26, 68, 52, 9);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = C.ice;
  ctx.font = "600 13px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("server", g.sx, g.sy);

  const shownAt = new Map(data.shown.map((s) => [s.client + ":" + s.seq, s.t]));
  const gaveAt = new Map(data.gave_up.map((s) => [s.client + ":" + s.seq, s.t]));
  const stageEnd = data.stats.duration + 0.4;

  for (let i = 0; i < n; i++) {
    const y = g.cy(i), dead = crash && i === n - 1;
    ctx.fillStyle = C.node;
    ctx.strokeStyle = dead ? C.coral : C.tealDeep;
    ctx.setLineDash(dead ? [3, 3] : []);
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(g.cx, y, 15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = dead ? C.coral : C.ice;
    ctx.font = "600 12px system-ui, sans-serif";
    ctx.fillText(dead ? "✕" : "C" + (i + 1), g.cx, y + 0.5);
    if (dead) {
      ctx.fillStyle = C.mute;
      ctx.font = "11px system-ui, sans-serif";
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
        ctx.fillStyle = C.teal;
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.fillStyle = "#06222a";
        ctx.font = "600 10px ui-monospace, monospace";
        ctx.fillText(String(s), x + 11, y + 0.5);
        const age = t - shownT;
        if (age < 0.35) {
          ctx.strokeStyle = `rgba(111,195,201,${0.7 * (1 - age / 0.35)})`;
          roundRect(ctx, x - 3 - age * 14, y - 11 - age * 14, 28 + age * 28, 22 + age * 28, 7);
          ctx.stroke();
        }
      } else if (gaveT !== undefined && gaveT <= t) {
        ctx.strokeStyle = C.coral;
        ctx.fillStyle = "rgba(232,116,95,.28)";
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = C.coral;
        ctx.font = "600 10px ui-monospace, monospace";
        ctx.fillText("✕", x + 11, y + 0.5);
      } else if (t >= stageEnd && submitted) {
        ctx.strokeStyle = "#8a4a4a";
        ctx.fillStyle = "rgba(232,116,95,.12)";
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#b87a70";
        ctx.font = "10px ui-monospace, monospace";
        ctx.fillText(String(s), x + 11, y + 0.5);
      } else {
        ctx.strokeStyle = submitted ? "#34507a" : "#1b2840";
        ctx.setLineDash(submitted ? [] : [2, 3]);
        roundRect(ctx, x, y - 8, 22, 16, 4);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = submitted ? C.mute : "#3a4a66";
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
    const color = p.kind === "ack" ? C.teal : p.retry ? C.coral : C.gold;
    const at = (f) => [from[0] + (to[0] - from[0]) * f, from[1] + (to[1] - from[1]) * f + jitter];
    if (p.lost) {
      const fly = 0.06, burst = 0.45, age = t - p.t;
      if (age > fly + burst) continue;
      if (age <= fly) {
        const [x, y] = at((age / fly) * 0.5);
        dot(ctx, x, y, color, 1);
      } else {
        const [x, y] = at(0.5), b = (age - fly) / burst;
        ctx.strokeStyle = `rgba(232,116,95,${1 - b})`;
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
  const shown = data.shown.filter((s) => s.t <= t).length;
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
    `${sent} datagrams · ${lost} lost` + (key === "reliable" ? ` · ${retries} resent` : "") + (gave ? ` · ${gave} reported undeliverable` : "");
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
    s += `<line x1="64" x2="604" y1="${y(v)}" y2="${y(v)}" stroke="#22304a"/><text x="54" y="${y(v) + 4}" text-anchor="end" fill="#a3adbd" font-size="11" font-family="ui-monospace,monospace">${Math.round(v * 100)}%</text>`;
  }
  for (const l of LOSSES) s += `<text x="${x(l)}" y="279" text-anchor="middle" fill="#a3adbd" font-size="11" font-family="ui-monospace,monospace">${Math.round(l * 100)}%</text>`;
  s += `<text x="334" y="298" text-anchor="middle" fill="#a3adbd" font-size="11">packets lost on the link</text>`;
  s += `<text x="14" y="146" transform="rotate(-90 14 146)" text-anchor="middle" fill="#a3adbd" font-size="11">alerts shown</text>`;
  for (const [key, color, label] of [["naive", "#deb780", "plain UDP"], ["reliable", "#6fc3c9", "UDP Alerts"]]) {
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

window.__demo = { state: () => ({ T, end, playing, result }), call };
rerun();
