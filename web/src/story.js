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
let auto = 0;
let token = 0; // bumped by every new request so an old animation stops

function mini(p) {
  const arrow = p.kind === "ack" ? "◀" : "▶";
  return `<span class="mini ${p.kind}${p.lost ? " lost" : ""}" aria-hidden="true">server <i></i>${p.lost ? "✕" : arrow}<i></i> C${p.client + 1}</span>`;
}

function render() {
  token++; auto++;
  const chosen = pick(state.result);
  $("stepAuto").textContent = "Play all";
  if (!chosen) {
    steps = [];
    list.innerHTML = "";
    $("followNote").textContent = "No alert got through in this run, so there is no journey to follow. Lower the loss or allow more resends.";
    return;
  }
  steps = stepsFor(state.result, chosen);
  const lossless = !chosen.list.some((p) => p.lost);
  $("followNote").textContent = lossless
    ? "Nothing was dropped on this alert's path. Drag the loss up on the Race section to see a retry."
    : `Alert #${chosen.seq} to client C${chosen.client + 1}, taken from the race. Step through its ${chosen.list.length} datagrams, then the same alert over plain UDP.`;
  stage.querySelector(".end-client b").textContent = "C" + (chosen.client + 1);
  list.innerHTML = steps.map((s, i) => `<li data-i="${i}" tabindex="0"><span class="when mono">${s.at}</span><h3>${s.title}</h3><p>${s.text}</p>${mini(s.p)}</li>`).join("");
  active = -1;
  paint(0, 1);
}

// Draws step `index` with its datagram `progress` (0 to 1) of the way across.
function paint(index, progress) {
  const items = list.children;
  if (!steps.length || !items[index]) return;
  const s = steps[index], p = s.p;
  if (index !== active) {
    active = index;
    for (let i = 0; i < items.length; i++) { items[i].classList.toggle("on", i === index); items[i].classList.toggle("past", i < index); }
    items[index].scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
    $("stepCount").textContent = `${index + 1} of ${steps.length}`;
    $("stepBack").disabled = index === 0;
    $("stepNext").textContent = index === steps.length - 1 ? "Start again" : "Next datagram";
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

const frames = () => new Promise((r) => requestAnimationFrame(r));
// Flies one datagram across; resolves when it lands (or at once with reduced motion).
async function fly(index, ms = 1000) {
  const mine = ++token;
  if (reduceMotion) { paint(index, 1); return true; }
  const t0 = performance.now();
  for (;;) {
    const k = Math.min(1, (performance.now() - t0) / ms);
    paint(index, k);
    if (k >= 1) return mine === token;
    await frames();
    if (mine !== token) return false;
  }
}
const goTo = (i) => { auto++; $("stepAuto").textContent = "Play all"; return fly(Math.max(0, Math.min(steps.length - 1, i))); };
$("stepNext").onclick = () => goTo(active >= steps.length - 1 ? 0 : active + 1);
$("stepBack").onclick = () => goTo(active - 1);
list.addEventListener("click", (e) => { const li = e.target.closest("li"); if (li) goTo(Number(li.dataset.i)); });
list.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches("li")) { e.preventDefault(); goTo(Number(e.target.dataset.i)); } });
// the play-all run that is current; any other control cancels it
$("stepAuto").onclick = async () => {
  if ($("stepAuto").textContent === "Pause") { auto++; token++; $("stepAuto").textContent = "Play all"; return; }
  const mine = ++auto;
  $("stepAuto").textContent = "Pause";
  for (let i = active >= steps.length - 1 ? 0 : Math.max(active, 0); i < steps.length; i++) {
    if (mine !== auto || !(await fly(i, 1100))) return;
    await new Promise((r) => setTimeout(r, 650));
  }
  if (mine === auto) $("stepAuto").textContent = "Play all";
};

// ---- beat 3: the same settings, with the last client switched off --------------------------------
let crashDirty = true;
let crashReq = 0;
let crashVisible = false;
async function renderCrash() {
  if (!crashDirty || !crashVisible) return;
  crashDirty = false;
  const mine = ++crashReq;
  const params = { ...state.result.params, crash: true, dedupe_off: false, max_retries: Number($("crRetries").value), initial_rto: Number($("crRto").value) };
  const run = await call("simulate", params);
  if (mine !== crashReq) return;
  const dead = params.clients - 1, who = "C" + params.clients;
  const gave = run.reliable.gave_up.find((g) => g.client === dead && g.seq === 1);
  const sends = run.reliable.packets.filter((p) => p.kind === "alert" && p.client === dead && p.seq === 1);
  if (!gave || !sends.length) { $("ladder").innerHTML = "<li>With these settings the server never reached a verdict in this run. Allow more resends.</li>"; return; }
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

for (const id of ["crRetries", "crRto"]) {
  $(id).oninput = () => {
    $("crRetriesOut").textContent = $("crRetries").value;
    $("crRtoOut").textContent = Number($("crRto").value).toFixed(1) + " s";
    crashDirty = true;
    crash();
  };
}
onResult(() => { render(); crashDirty = true; crash(); });
