// Beats 2 and 3: one real alert followed datagram by datagram, and what happens to a crashed client.
import { $, call, onResult, reduceMotion, state } from "./app.js";

const secs = (t) => `${t.toFixed(3)} s`;

// The extra sequence numbers an ACK carries (selective acknowledgement), read from its real bytes:
// a 15 byte header, then four bytes per number, then the CRC.
const alsoAcks = (p) => (p.hex.slice(30, -8).match(/.{8}/g) || []).map((h) => parseInt(h, 16));

// The first acknowledgement to reach the server that covers this alert. It may be for a later one.
const carrier = (packets, client, seq) =>
  packets
    .filter((p) => p.kind === "ack" && !p.lost && p.client === client && (p.seq === seq || alsoAcks(p).includes(seq)))
    .sort((a, b) => a.arrive[0] - b.arrive[0])[0];

// The most telling (client, alert) pair of the run: one that plain UDP missed and that needed a retry.
function pick(result) {
  const groups = new Map();
  for (const p of result.reliable.packets) {
    const key = p.client + ":" + p.seq;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(p);
  }
  const has = (run, c, s) => run.shown.some((x) => x.client === c && x.seq === s);
  let best = null;
  for (const list of groups.values()) {
    const { client, seq } = list[0];
    if (!has(result.reliable, client, seq)) continue;
    const score =
      (has(result.naive, client, seq) ? 0 : 10) +
      (list.some((p) => p.lost && p.kind === "alert") ? 4 : 0) +
      (list.some((p) => p.lost && p.kind === "ack") ? 3 : 0) -
      Math.max(0, list.length - 6) * 3;
    if (!best || score > best.score) best = { client, seq, list, score };
  }
  const heard = best && carrier(result.reliable.packets, best.client, best.seq);
  if (heard && heard.seq !== best.seq) best.list = [...best.list, heard].sort((a, b) => a.t - b.t);
  return best;
}

// Turns the datagrams into steps, tracking what each end knows after every one.
function stepsFor(result, chosen) {
  const who = "C" + (chosen.client + 1), n = chosen.seq;
  let shown = false, acked = false;
  const steps = chosen.list.map((p) => {
    const step = { p };
    if (p.kind === "alert") {
      step.title = p.retry ? `Nothing heard for ${p.since_prev.toFixed(3)} s: send it again` : `The server sends alert #${n} to ${who}`;
      if (p.lost) step.text = "The network drops it.";
      else if (!shown) step.text = `It arrives. ${who} shows it, once.`;
      else step.text = `${who} already has it, so it acknowledges again and does not show it twice.`;
      if (!p.lost) shown = true;
    } else if (p.seq !== n) {
      step.title = `${who} acknowledges #${p.seq}, and lists #${n} too`;
      step.text = `Each acknowledgement repeats recent numbers. The server now knows #${n} arrived and stops its timer.`;
      acked = true;
    } else {
      step.title = `${who} acknowledges`;
      step.text = p.lost ? "The acknowledgement is dropped. The server has not heard yet." : acked ? "The server already knows." : "It arrives. The server stops its timer.";
      if (!p.lost) acked = true;
    }
    step.client = shown ? `#${n} shown` : "waiting";
    step.server = acked ? "ACK received" : "waiting for an ACK";
    step.at = secs(p.t);
    return step;
  });
  const first = result.naive.packets.find((p) => p.client === chosen.client && p.seq === n);
  steps.push({
    plain: true,
    title: "Plain UDP, the same alert",
    text: first.lost
      ? `Sent once at ${secs(first.t)} and dropped. There is no second try, and the server never finds out.`
      : "It happened to arrive this time. Had it been dropped, nobody would have known.",
    p: first,
    client: first.lost ? "never shown" : `#${n} shown`,
    server: "not listening",
    at: secs(first.t),
  });
  return steps;
}

const stage = $("followStage");
const list = $("followSteps");
let steps = [];
let active = -1;

function mini(p) {
  const arrow = p.kind === "ack" ? "◀" : "▶";
  return `<span class="mini ${p.kind}${p.lost ? " lost" : ""}" aria-hidden="true">server <i></i>${p.lost ? "✕" : arrow}<i></i> C${p.client + 1}</span>`;
}

function render() {
  const chosen = pick(state.result);
  if (!chosen) {
    steps = [];
    list.innerHTML = "";
    $("followNote").textContent = "No alert got through in this run, so there is no journey to follow. Lower the loss or allow more resends.";
    return;
  }
  steps = stepsFor(state.result, chosen);
  const lossless = !chosen.list.some((p) => p.lost);
  $("followNote").textContent = lossless
    ? "Nothing was dropped on this alert's path. Drag the loss up at the top to see a retry."
    : `Alert #${chosen.seq} to client C${chosen.client + 1}, taken from the run above. Scroll to step through its ${chosen.list.length} datagrams.`;
  stage.querySelector(".end-client b").textContent = "C" + (chosen.client + 1);
  list.innerHTML = steps.map((s) => `<li><span class="when mono">${s.at}</span><h3>${s.title}</h3><p>${s.text}</p>${mini(s.p)}</li>`).join("");
  active = -1;
  update();
}

// The scroll position is the clock: it decides the step, and how far that datagram has flown.
function update() {
  if (!steps.length || reduceMotion) return;
  const line = innerHeight * (innerWidth <= 860 ? 0.78 : 0.6);
  const items = list.children;
  let index = 0;
  for (let i = 0; i < items.length; i++) if (items[i].getBoundingClientRect().top <= line) index = i;
  const box = items[index].getBoundingClientRect();
  const progress = Math.min(1, Math.max(0, (line - box.top) / (box.height * 0.55)));
  const s = steps[index], p = s.p;
  if (index !== active) {
    active = index;
    for (let i = 0; i < items.length; i++) items[i].classList.toggle("on", i === index);
  }
  const down = p.dir === "down";
  const travel = p.lost ? Math.min(0.55, progress * 0.8) : progress;
  const broken = p.lost && progress > 0.68 ? Math.min(1, (progress - 0.68) / 0.32) : 0;
  const landed = progress >= (p.lost ? 0.68 : 1);
  stage.style.setProperty("--x", String(down ? travel : 1 - travel));
  stage.style.setProperty("--broken", String(broken));
  stage.dataset.kind = p.kind === "ack" ? "ack" : p.retry ? "retry" : "alert";
  stage.dataset.fate = p.lost && broken > 0 ? "lost" : "ok";
  stage.querySelector(".packet b").textContent = p.kind === "ack" ? `ACK ${p.seq}` : `#${p.seq}`;
  const before = steps[index - 1];
  const fresh = s.plain ? { server: "not listening", client: "waiting" } : { server: before?.server ?? "waiting for an ACK", client: before?.client ?? "waiting" };
  const now = landed ? s : fresh;
  stage.querySelector(".end-server span").textContent = now.server;
  stage.querySelector(".end-client span").textContent = now.client;
  stage.querySelector(".link-label").textContent = s.plain ? "plain UDP" : "UDP Alerts";
}

let queued = false;
addEventListener("scroll", () => {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; update(); });
}, { passive: true });
addEventListener("resize", update);

// ---- beat 3: the same settings, with the last client switched off --------------------------------
let crashDirty = true;
let crashVisible = false;
async function renderCrash() {
  if (!crashDirty || !crashVisible) return;
  crashDirty = false;
  const params = { ...state.result.params, crash: true, dedupe_off: false };
  const run = await call("simulate", params);
  const dead = params.clients - 1, who = "C" + params.clients;
  const gave = run.reliable.gave_up.find((g) => g.client === dead && g.seq === 1);
  const sends = run.reliable.packets.filter((p) => p.kind === "alert" && p.client === dead && p.seq === 1);
  if (!gave || !sends.length) return;
  const waits = sends.map((p, i) => (sends[i + 1]?.t ?? gave.t) - p.t);
  const longest = Math.max(...waits);
  $("ladder").innerHTML =
    sends.map((p, i) => `<li><span class="mono">send ${i + 1}</span><span class="wait"><i style="width:${(100 * waits[i]) / longest}%"></i></span><span class="mono">waits ${waits[i].toFixed(2)} s</span></li>`).join("") +
    `<li class="report"><span class="mono">${gave.t.toFixed(2)} s</span><strong>Server reports: alert #1 could not be delivered to ${who}</strong></li>`;
  const failed = run.reliable.gave_up.filter((g) => g.client === dead).length;
  const others = run.reliable.shown.filter((s) => s.client !== dead && !s.repeat).length;
  $("crashSum").textContent = `${failed} of ${params.alerts} alerts to ${who} reported undeliverable. The other clients were shown ${others} of ${(params.clients - 1) * params.alerts}. Plain UDP sent ${who} each alert once and reported nothing.`;
}
const crash = () => renderCrash().catch((err) => { $("crashSum").textContent = "The simulation failed: " + err.message; });
new IntersectionObserver(([e]) => { crashVisible = e.isIntersecting; if (state.result) crash(); }, { rootMargin: "400px" }).observe($("crashed"));

onResult(() => { render(); crashDirty = true; crash(); });
