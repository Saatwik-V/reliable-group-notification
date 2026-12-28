// UDP Alerts in the browser. Python runs in worker.js; this file owns the state and the controls.
import { createRace } from "./race.js";

export const $ = (id) => document.getElementById(id);
export const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
export const ALERTS = 8;

// ---- talking to the Python worker ------------------------------------------------------------
const worker = new Worker("worker.js");
const pending = new Map();
let nextId = 1;
let markReady;
const ready = new Promise((r) => (markReady = r));

function status(text, error) {
  const el = $("loading");
  el.hidden = !text;
  el.textContent = text;
  el.classList.toggle("error", Boolean(error));
}
const fail = (message) => status("Could not start Python in this browser: " + message, true);

worker.onmessage = ({ data }) => {
  if (data.type === "progress") {
    status(data.text);
  } else if (data.type === "ready") {
    status("Running the first network…");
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

export async function call(fn, params) {
  await ready;
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, fn, params });
  });
}

// ---- state -------------------------------------------------------------------------------------
let seed = 3;
export const state = { result: null, T: 0, end: 1, playing: false };
const resultListeners = [];
const timeListeners = [];
export const onResult = (fn) => { resultListeners.push(fn); if (state.result) fn(); };
export const onTime = (fn) => { timeListeners.push(fn); if (state.result) fn(state.T); };

export function params() {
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

const race = createRace({ naive: $("cNaive"), reliable: $("cReliable") });
race.layout(Number($("clients").value));

let debounce;
let requestCount = 0;
export function rerun() {
  clearTimeout(debounce);
  const mine = ++requestCount;
  debounce = setTimeout(async () => {
    await ready;
    if (mine !== requestCount) return; // a newer setting arrived while Python was starting
    try {
      const data = await call("simulate", params());
      if (mine === requestCount) setResult(data);
    } catch (err) {
      status("The simulation failed: " + err.message, true);
    }
  }, 120);
}

let finishedShown = false;
const lede = $("verdict").innerHTML;

function setResult(data) {
  state.result = data;
  status("");
  race.layout(data.params.clients);
  state.end = Math.max(data.naive.stats.duration, data.reliable.stats.duration) + 1.2;
  state.T = reduceMotion ? state.end : 0;
  state.playing = !reduceMotion;
  finishedShown = false;
  $("verdict").innerHTML = lede;
  resultListeners.forEach((fn) => fn());
  frame();
  start();
}

// ---- playback ----------------------------------------------------------------------------------
function verdict() {
  const n = state.result.naive.stats, r = state.result.reliable.stats, p = state.result.params;
  const total = n.expected;
  let html;
  if (p.loss === 0 && !p.crash) {
    html = `A perfect link: both show all ${total}. Acknowledgements cost ${r.datagrams - n.datagrams} extra datagrams. Now drag the loss up.`;
  } else {
    html = `Plain UDP showed <span class="gold">${n.displayed} of ${total}</span> and never knew which were missing. UDP Alerts showed <b>${r.displayed} of ${total}</b>`;
    if (r.reported_failed) html += ` and reported ${r.reported_failed} it could not deliver`;
    html += `, using ${r.datagrams} datagrams against ${n.datagrams}.`;
  }
  if (n.repeat_shows + r.repeat_shows) html += ` Duplicate suppression is off: ${r.repeat_shows} alerts were shown twice.`;
  $("verdict").innerHTML = html;
}

function frame() {
  if (!state.result) return;
  race.draw(state.result, state.T);
  $("scrub").value = String(Math.round((state.T / state.end) * 1000));
  $("clock").textContent = `${state.T.toFixed(1)} s`;
  $("play").textContent = state.playing ? "Pause" : "Play";
  timeListeners.forEach((fn) => fn(state.T));
  const done = state.T >= state.end - 1e-9;
  if (done && !finishedShown) verdict();
  if (!done && finishedShown) $("verdict").innerHTML = lede;
  finishedShown = done;
}

let raf = 0;
let last = 0;
function loop(now) {
  raf = 0;
  state.T = Math.min(state.end, state.T + (Math.max(0, now - last) / 1000) * Number($("speed").value));
  last = now;
  if (state.T >= state.end) state.playing = false;
  frame();
  if (state.playing) raf = requestAnimationFrame(loop);
}
function start() {
  cancelAnimationFrame(raf);
  last = performance.now();
  if (state.playing) raf = requestAnimationFrame(loop);
}
function seek(t, playing) {
  state.T = t;
  state.playing = playing;
  frame();
  start();
}

// ---- controls ----------------------------------------------------------------------------------
function cfgText() {
  const p = params();
  return `ReliabilityConfig(initial_rto=${p.initial_rto}, max_retries=${p.max_retries}, adaptive_rto=${p.adaptive_rto ? "True" : "False"})` +
    `\nNetworkConditions(loss=${p.loss}, duplicate=${p.duplicate}, delay_min=${p.delay_min}, delay_max=${p.delay_max})` +
    (p.dedupe_off ? "\nDedupeWindow.add = lambda self, seq: True   # the break" : "");
}
function changed() {
  $("lossOut").textContent = $("loss").value + "%";
  $("rtoOut").textContent = Number($("rto").value).toFixed(1) + " s";
  $("retriesOut").textContent = $("retries").value;
  $("dupOut").textContent = $("dup").value + "%";
  $("breakNote").hidden = !$("dedupeOff").checked;
  $("cfgLine").textContent = cfgText();
  rerun();
}
for (const id of ["loss", "rto", "retries", "dup"]) $(id).oninput = changed;
for (const id of ["adaptive", "dedupeOff", "clients"]) $(id).onchange = changed;
$("clients").addEventListener("change", () => { if (!state.result) race.layout(Number($("clients").value)); });
$("crash").onchange = () => { $("speed").value = $("crash").checked ? "4" : "1"; changed(); };
$("roll").onclick = () => { seed = Math.floor(Math.random() * 1e6); rerun(); };
$("knobReset").onclick = () => {
  $("rto").value = "0.5"; $("retries").value = "6"; $("dup").value = "0";
  $("adaptive").checked = true; $("dedupeOff").checked = false;
  changed();
};
$("play").onclick = () => seek(state.T >= state.end ? 0 : state.T, !state.playing);
$("restart").onclick = () => seek(0, true);
$("scrub").oninput = () => seek((Number($("scrub").value) / 1000) * state.end, false);
$("cfgLine").textContent = cfgText();
new ResizeObserver(() => { race.layout(state.result?.params.clients ?? Number($("clients").value)); if (state.result) race.draw(state.result, state.T); }).observe($("cNaive").parentElement);

// The nav's highlight springs to the section being read.
const nav = document.querySelector(".pill");
const links = [...nav.querySelectorAll("a")];
function mark(link) {
  links.forEach((l) => l.classList.toggle("on", l === link));
  links.forEach((l) => (l === link ? l.setAttribute("aria-current", "true") : l.removeAttribute("aria-current")));
  const bg = nav.querySelector(".pill-bg");
  bg.style.width = link.offsetWidth + "px";
  bg.style.transform = `translateX(${link.offsetLeft}px)`;
}
const section = (link) => document.querySelector(link.getAttribute("href"));
const spy = new IntersectionObserver((entries) => {
  for (const e of entries) if (e.isIntersecting) mark(links.find((l) => section(l) === e.target) ?? links[1]);
}, { rootMargin: "-45% 0px -50% 0px" });
for (const el of [...links.map(section), $("crashed")]) spy.observe(el);
mark(links[0]);
addEventListener("resize", () => mark(nav.querySelector(".on")));

// The section nav appears once the race has scrolled away, so it never covers the controls.
new IntersectionObserver(([e]) => document.querySelector(".pill").classList.toggle("shown", e.intersectionRatio < 0.35), { threshold: [0, 0.35, 1] }).observe($("race"));

window.__demo = { state: () => ({ T: state.T, end: state.end, playing: state.playing, result: state.result }), call };
changed();
call("run_code", "")
  .catch(() => {})
  .then(() => Promise.all([import("./story.js"), import("./wire.js"), import("./proof.js")]))
  .catch((err) => console.error(err));
