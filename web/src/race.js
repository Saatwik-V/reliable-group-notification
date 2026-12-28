// The two panels of the first screen. Every dot is one datagram from the run; nothing is invented.
const COLOR = { alert: "#ffd84a", retry: "#ff8a50", ack: "#9fe8ff" };
const ROW = 36;
const TOP = 22;
const FLY = 0.06; // a lost datagram flies this long before it breaks
const BURST = 0.55;

export function createRace(canvases) {
  const panels = Object.entries(canvases).map(([key, canvas]) => ({
    key,
    canvas,
    score: canvas.closest("article").querySelector(".big"),
    facts: canvas.closest("article").querySelector(".facts"),
  }));
  let clients = 4;

  function layout(n) {
    clients = n;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    for (const { canvas } of panels) {
      const w = canvas.clientWidth || 320, h = TOP + n * ROW;
      canvas.style.height = h + "px";
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      canvas.getContext("2d").setTransform(dpr, 0, 0, dpr, 0, 0);
      geometry(canvas);
      scene(canvas.getContext("2d"), canvas.geo, null);
    }
  }

  function geometry(canvas) {
    const w = canvas.clientWidth || 320;
    const sx = Math.max(30, w * 0.08);
    const cx = Math.max(sx + 76, w * 0.46);
    const chip0 = cx + 22;
    const pitch = Math.min(30, (w - chip0) / 8);
    canvas.geo = { w, h: TOP + clients * ROW, sx, sy: TOP + (clients * ROW) / 2, cx, cy: (i) => TOP + i * ROW + ROW / 2, chip0, pitch, chip: pitch - 4 };
  }

  // Links and nodes. With no data yet (Python still loading) the chips are just empty slots.
  function scene(ctx, g, data) {
    ctx.clearRect(0, 0, g.w, g.h);
    const crash = data?.crash;
    ctx.textBaseline = "middle";
    for (let i = 0; i < clients; i++) {
      const dead = crash && i === clients - 1, y = g.cy(i);
      ctx.strokeStyle = dead ? "rgba(255,138,80,.55)" : "rgba(255,255,255,.22)";
      ctx.lineWidth = 1;
      ctx.setLineDash(dead ? [4, 5] : []);
      ctx.beginPath();
      ctx.moveTo(g.sx + 26, g.sy);
      ctx.lineTo(g.cx - 13, y);
      ctx.stroke();
      ctx.strokeStyle = dead ? COLOR.retry : "rgba(255,255,255,.9)";
      ctx.fillStyle = "rgba(255,255,255,.08)";
      ctx.setLineDash(dead ? [3, 3] : []);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(g.cx, y, 13, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = dead ? COLOR.retry : "#fff";
      ctx.font = "600 11px 'Bricolage Grotesque', system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(dead ? "✕" : "C" + (i + 1), g.cx, y + 0.5);
    }
    ctx.fillStyle = "rgba(255,255,255,.1)";
    ctx.strokeStyle = "rgba(255,255,255,.9)";
    ctx.lineWidth = 1.5;
    box(ctx, g.sx - 26, g.sy - 22, 52, 44, 8);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#fff";
    ctx.font = "600 12px 'Bricolage Grotesque', system-ui, sans-serif";
    ctx.fillText("server", g.sx, g.sy);
    if (!data) {
      ctx.strokeStyle = "rgba(255,255,255,.18)";
      ctx.setLineDash([2, 3]);
      for (let i = 0; i < clients; i++) for (let s = 0; s < 8; s++) { box(ctx, g.chip0 + s * g.pitch, g.cy(i) - 8, g.chip, 16, 4); ctx.stroke(); }
      ctx.setLineDash([]);
    }
  }

  function box(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
  }

  function chip(ctx, g, x, y, label, fill, stroke, ink, dash) {
    box(ctx, x, y - 8, g.chip, 16, 4);
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.setLineDash(dash || []); ctx.stroke(); ctx.setLineDash([]); }
    ctx.fillStyle = ink;
    ctx.fillText(label, x + g.chip / 2, y + 0.5);
  }

  function drawPanel(panel, data, params, t) {
    const g = panel.canvas.geo, ctx = panel.canvas.getContext("2d");
    scene(ctx, g, params);

    const shownAt = new Map(), repeats = new Map();
    for (const s of data.shown) {
      const k = s.client + ":" + s.seq;
      if (!s.repeat) shownAt.set(k, s.t);
      else if (s.t <= t) repeats.set(k, (repeats.get(k) || 0) + 1);
    }
    const gaveAt = new Map(data.gave_up.map((s) => [s.client + ":" + s.seq, s.t]));
    const stageEnd = data.stats.duration + 0.4;
    ctx.lineWidth = 1.5;
    ctx.textAlign = "center";
    for (let i = 0; i < clients; i++) {
      const y = g.cy(i);
      for (let s = 1; s <= params.alerts; s++) {
        const x = g.chip0 + (s - 1) * g.pitch, k = i + ":" + s;
        const submitted = (data.sent_at[String(s)] ?? Infinity) <= t;
        const shownT = shownAt.get(k), gaveT = gaveAt.get(k);
        ctx.font = "600 10px 'Spline Sans Mono', ui-monospace, monospace";
        if (shownT !== undefined && shownT <= t) {
          chip(ctx, g, x, y, String(s), "#fff", null, "#1626d8");
          const again = repeats.get(k);
          if (again) {
            ctx.fillStyle = COLOR.retry;
            box(ctx, x + g.chip - 13, y - 15, 17, 11, 3);
            ctx.fill();
            ctx.fillStyle = "#2a0d08";
            ctx.font = "700 9px 'Spline Sans Mono', ui-monospace, monospace";
            ctx.fillText("×" + (again + 1), x + g.chip - 4.5, y - 9);
          }
          const age = t - shownT;
          if (age < 0.35) {
            ctx.strokeStyle = `rgba(255,255,255,${0.8 * (1 - age / 0.35)})`;
            box(ctx, x - 2 - age * 14, y - 10 - age * 14, g.chip + 4 + age * 28, 20 + age * 28, 7);
            ctx.stroke();
          }
        } else if (gaveT !== undefined && gaveT <= t) {
          chip(ctx, g, x, y, "✕", "rgba(255,138,80,.3)", COLOR.retry, COLOR.retry);
        } else if (t >= stageEnd && submitted) {
          chip(ctx, g, x, y, String(s), "rgba(255,138,80,.14)", COLOR.retry, COLOR.retry);
        } else {
          chip(ctx, g, x, y, String(s), null, submitted ? "rgba(255,255,255,.55)" : "rgba(255,255,255,.2)", submitted ? "rgba(255,255,255,.7)" : "rgba(255,255,255,.4)", submitted ? null : [2, 3]);
        }
      }
    }

    let sent = 0, lost = 0, resent = 0;
    for (const [index, p] of data.packets.entries()) {
      if (p.t > t) break;
      sent++;
      if (p.lost) lost++;
      if (p.retry) resent++;
      const y0 = g.cy(p.client), jitter = ((p.seq % 3) - 1) * 3;
      const down = p.dir === "down";
      const from = down ? [g.sx + 26, g.sy] : [g.cx - 13, y0];
      const to = down ? [g.cx - 13, y0] : [g.sx + 26, g.sy];
      const color = p.kind === "ack" ? COLOR.ack : p.retry ? COLOR.retry : COLOR.alert;
      const at = (f) => [from[0] + (to[0] - from[0]) * f, from[1] + (to[1] - from[1]) * f + jitter];
      if (p.lost) {
        const age = t - p.t;
        if (age > FLY + BURST) continue;
        if (age <= FLY) dot(ctx, at((age / FLY) * 0.5), color);
        else shatter(ctx, at(0.5), color, (age - FLY) / BURST, index);
      } else {
        for (const arrive of p.arrive) {
          if (t > arrive + 0.05) continue;
          dot(ctx, at(Math.min(1, (t - p.t) / Math.max(0.001, arrive - p.t))), color, p.retry);
        }
      }
    }

    const shown = data.shown.reduce((n, s) => n + (s.t <= t && !s.repeat ? 1 : 0), 0);
    const gave = data.gave_up.reduce((n, s) => n + (s.t <= t ? 1 : 0), 0);
    const twice = data.shown.reduce((n, s) => n + (s.t <= t && s.repeat ? 1 : 0), 0);
    roll(panel.score, shown, data.stats.expected);
    panel.facts.textContent =
      `${sent} datagrams, ${lost} lost` +
      (panel.key === "reliable" ? `, ${resent} resent` : "") +
      (gave ? `, ${gave} reported undeliverable` : "") +
      (twice ? `, ${twice} shown twice` : "");
  }

  return {
    layout,
    draw(result, t) {
      for (const panel of panels) drawPanel(panel, result[panel.key], result.params, t);
    },
  };
}

function dot(ctx, [x, y], color, ring) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, 4, 0, Math.PI * 2);
  ctx.fill();
  if (ring) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x, y, 7, 0, Math.PI * 2);
    ctx.stroke();
  }
}

// A lost datagram breaks into pieces where the network dropped it, and the pieces fall away.
function shatter(ctx, [x, y], color, age, seed) {
  ctx.globalAlpha = 1 - age;
  ctx.fillStyle = color;
  for (let k = 0; k < 6; k++) {
    const angle = (seed * 2.4 + k) * 1.05, reach = 4 + 14 * age * (1 + (k % 3) * 0.3);
    ctx.fillRect(x + Math.cos(angle) * reach - 1.5, y + Math.sin(angle) * reach + 16 * age * age - 1.5, 3, 3);
  }
  ctx.strokeStyle = "#ff8a50";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(x - 4, y - 4);
  ctx.lineTo(x + 4, y + 4);
  ctx.moveTo(x + 4, y - 4);
  ctx.lineTo(x - 4, y + 4);
  ctx.stroke();
  ctx.globalAlpha = 1;
}

// "18 / 32" as rolling digit wheels. The text stays readable to screen readers.
function roll(el, value, total) {
  const text = `${value} / ${total}`;
  if (el.dataset.value === text) return;
  el.dataset.value = text;
  el.setAttribute("aria-label", text);
  const digits = String(value).padStart(String(total).length, " ");
  if (el.dataset.total !== String(total)) {
    el.dataset.total = String(total);
    const wheel = '<span class="wheel" aria-hidden="true"><span>' + [..."0123456789"].map((d) => `<i>${d}</i>`).join("") + "</span></span>";
    el.innerHTML = wheel.repeat(digits.length) + `<span aria-hidden="true" class="of">/${total}</span>`;
  }
  el.querySelectorAll(".wheel").forEach((w, i) => {
    w.classList.toggle("blank", digits[i] === " ");
    w.firstChild.style.transform = `translateY(${-(Number(digits[i]) || 0)}em)`;
  });
}
