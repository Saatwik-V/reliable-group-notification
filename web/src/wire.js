// Beat 4: every datagram of the run, as a diagram and as a list, and the bytes of any one of them.
import { $, call, onResult, onTime, state } from "./app.js";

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

const COLOR = { alert: "#ffd84a", retry: "#ff8a50", ack: "#9fe8ff" };
const colorOf = (p) => (p.kind === "ack" ? COLOR.ack : p.retry ? COLOR.retry : COLOR.alert);
const who = (p) => "C" + (p.client + 1);

const canvas = $("map");
const list = $("wireList");
let run = null;
let rows = [];
let marks = []; // one per datagram: where it is drawn
let selected = -1;
let hovered = -1;
let current = 0; // the list's single tab stop
let visible = false;
let shownCount = -1;

function renderWire() {
  run = state.result[$("wireMode").value];
  marks = []; // the old run's positions must not be drawn against the new list
  list.innerHTML = "";
  rows = run.packets.map((p, i) => {
    const li = document.createElement("li");
    li.tabIndex = -1;
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", "false");
    li.className = p.lost ? "lost" : p.retry ? "retry" : p.kind;
    const what = (p.kind === "alert" ? "ALERT" : "ACK") + ` #${p.seq}` + (p.retry ? `, resend ${p.send_no - 1}` : "");
    li.innerHTML = `<span class="tm">${p.t.toFixed(3)}s</span><span>${p.dir === "down" ? "server → " + who(p) : who(p) + " → server"}</span><span class="wt">${what}</span><span class="st">${p.lost ? "lost" : "arrived"}</span>`;
    li.onclick = () => openPacket(p);
    li.onpointerenter = li.onfocus = () => hover(i);
    li.onpointerleave = li.onblur = () => hover(-1);
    list.appendChild(li);
    return li;
  });
  const lost = run.packets.filter((p) => p.lost).length;
  const twice = run.stats.repeat_shows;
  $("mapCount").textContent = `${run.packets.length} datagrams: ${run.packets.length - lost} arrived, ${lost} lost.` +
    (state.result.params.dedupe_off ? ` With suppression off, ${twice} ${twice === 1 ? "alert was" : "alerts were"} shown twice (ringed).` : "");
  selected = hovered = -1;
  current = 0;
  shownCount = -1;
  const first = run.packets.findIndex((p) => p.retry);
  openPacket(run.packets[Math.max(0, first)]);
  if (rows.length) list.scrollTop = Math.max(0, rows[selected].offsetTop - 60);
  layout();
}

// ---- the diagram: time runs left to right, the server is the top line, each client one below ----
function layout() {
  if (!run) return;
  const dpr = Math.min(devicePixelRatio || 1, 2);
  const n = state.result.params.clients, w = canvas.clientWidth, h = 48 + n * 44 + 22;
  canvas.style.height = h + "px";
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const end = Math.max(...run.packets.map((p) => Math.max(p.t, ...p.arrive)), 0.1);
  const x = (t) => 56 + (t / end) * (w - 70);
  const lane = (i) => (i < 0 ? 20 : 48 + i * 44 + 30);
  marks = run.packets.map((p) => {
    const y0 = p.dir === "down" ? lane(-1) : lane(p.client), y1 = p.dir === "down" ? lane(p.client) : lane(-1);
    const to = p.lost ? [x(p.t + 0.05), (y0 + y1) / 2] : [x(p.arrive[0]), y1];
    return { p, x0: x(p.t), y0, x1: to[0], y1: to[1], extra: p.arrive.slice(1).map((a) => [x(a), y1]) };
  });
  canvas.geo = { dpr, w, h, x, lane, end, n };
  draw();
}

function draw() {
  if (!run || !canvas.geo) return;
  const { dpr, w, h, x, lane, end, n } = canvas.geo;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  ctx.font = "11px 'Spline Sans Mono', ui-monospace, monospace";
  ctx.textBaseline = "middle";
  ctx.lineWidth = 1;
  for (let i = -1; i < n; i++) {
    ctx.strokeStyle = "rgba(255,255,255,.22)";
    ctx.beginPath();
    ctx.moveTo(52, lane(i));
    ctx.lineTo(w - 8, lane(i));
    ctx.stroke();
    ctx.fillStyle = "#dfe2ff";
    ctx.fillText(i < 0 ? "server" : "C" + (i + 1), 6, lane(i));
  }
  const step = Math.max(1, Math.ceil(end / Math.max(3, w / 110)));
  ctx.fillStyle = "#c3c8f8";
  ctx.textAlign = "center";
  for (let t = 0; t <= end; t += step) ctx.fillText(t + " s", x(t), h - 9);
  ctx.textAlign = "left";

  const focus = hovered >= 0 ? hovered : selected;
  marks.forEach((m, i) => mark(ctx, m, state.T >= m.p.t ? 1 : 0.25, i === focus));
  if (marks[focus]) mark(ctx, marks[focus], 1, true);

  // every time a client displayed an alert it had already displayed
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 1.5;
  for (const s of run.shown) {
    if (!s.repeat) continue;
    ctx.globalAlpha = state.T >= s.t ? 1 : 0.25;
    ctx.beginPath();
    ctx.arc(x(s.t), lane(s.client), 6, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

function mark(ctx, m, alpha, hot) {
  const color = colorOf(m.p);
  ctx.globalAlpha = alpha;
  for (const [x1, y1] of [[m.x1, m.y1], ...m.extra]) {
    if (hot) {
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.moveTo(m.x0, m.y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = hot ? 3.5 : 1.5;
    ctx.beginPath();
    ctx.moveTo(m.x0, m.y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.fillStyle = color;
    if (m.p.lost) {
      // broken off half way: a cross and the pieces
      ctx.beginPath();
      ctx.moveTo(x1 - 4, y1 - 4);
      ctx.lineTo(x1 + 4, y1 + 4);
      ctx.moveTo(x1 + 4, y1 - 4);
      ctx.lineTo(x1 - 4, y1 + 4);
      ctx.stroke();
      ctx.fillRect(x1 + 5, y1 + 3, 2, 2);
      ctx.fillRect(x1 + 2, y1 + 8, 2, 2);
    } else {
      ctx.beginPath();
      ctx.arc(x1, y1, hot ? 5 : 2.6, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.globalAlpha = 1;
}

// ---- the two views point at each other ---------------------------------------------------------
function scrollRow(i) {
  const li = rows[i];
  if (li.offsetTop < list.scrollTop || li.offsetTop + li.offsetHeight > list.scrollTop + list.clientHeight) {
    list.scrollTop = li.offsetTop - list.clientHeight / 2; // the list only, never the page
  }
}
function hover(i) {
  rows[hovered]?.classList.remove("hot");
  hovered = i;
  rows[hovered]?.classList.add("hot");
  draw();
}
function select(p) {
  const i = run.packets.indexOf(p);
  for (const [j, li] of rows.entries()) {
    li.classList.toggle("sel", j === i);
    li.setAttribute("aria-selected", String(j === i));
    li.tabIndex = j === i ? 0 : -1;
  }
  selected = current = i;
  draw();
}

function nearest(e) {
  const box = canvas.getBoundingClientRect();
  const px = e.clientX - box.left, py = e.clientY - box.top;
  let best = -1, dist = 12;
  marks.forEach((m, i) => {
    const dx = m.x1 - m.x0, dy = m.y1 - m.y0;
    const f = Math.max(0, Math.min(1, ((px - m.x0) * dx + (py - m.y0) * dy) / (dx * dx + dy * dy || 1)));
    const d = Math.hypot(px - m.x0 - f * dx, py - m.y0 - f * dy);
    if (d < dist) { dist = d; best = i; }
  });
  return best;
}
canvas.onpointermove = (e) => {
  const i = nearest(e);
  canvas.style.cursor = i >= 0 ? "pointer" : "";
  if (i === hovered) return;
  hover(i);
  if (i >= 0) scrollRow(i);
};
canvas.onpointerleave = () => hover(-1);
canvas.onclick = (e) => {
  const i = nearest(e);
  if (i >= 0) { openPacket(run.packets[i]); scrollRow(i); }
};
list.onkeydown = (e) => {
  const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10, Home: -1e9, End: 1e9 }[e.key];
  if (move !== undefined) {
    e.preventDefault();
    rows[current].tabIndex = -1;
    current = Math.max(0, Math.min(rows.length - 1, current + move));
    rows[current].tabIndex = 0;
    rows[current].focus({ preventScroll: true });
    scrollRow(current);
  } else if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    openPacket(run.packets[current]);
  }
};

function updateWire(t) {
  if (!run) return;
  let n = 0;
  for (const p of run.packets) if (p.t <= t) n++;
  if (n === shownCount) return;
  shownCount = n;
  rows.forEach((li, i) => li.classList.toggle("future", i >= n));
  if (visible) {
    if ($("wireFollow").checked && state.playing && n > 0) list.scrollTop = Math.max(0, rows[n - 1].offsetTop - list.clientHeight + rows[n - 1].offsetHeight + 4);
    draw();
  }
}

function segments(bytes) {
  const n = bytes.length;
  return [
    ["magic", 0, 2], ["ver", 2, 3], ["type", 3, 4], ["prio", 4, 5], ["session", 5, 9], ["seq", 9, 13], ["length", 13, 15],
    ["payload", 15, n - 4], ["crc32", n - 4, n],
  ].filter(([, a, b]) => b > a);
}
function openPacket(p) {
  select(p);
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


$("wireMode").onchange = () => state.result && renderWire();
new ResizeObserver(layout).observe(canvas.parentElement);
new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) draw(); }).observe(canvas);
onResult(renderWire);
onTime(updateWire);
