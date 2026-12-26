"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const post = async (path, body = {}) => {
  try {
    return (await fetch(path, { method: "POST", headers: { "X-Dart": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) })).ok;
  } catch { return false; }
};
/* En färg per spelare, i kastordning. Vit text går att läsa på alla. */
const COLOURS = ["#d93a0c", "#2433d6", "#b8106f", "#0a7547", "#6a22c4", "#04707c", "#a50f34", "#855400"];
const JUL_COLOURS = ["#c2121f", "#0b6b41", "#1f3fa8", "#8a4b00", "#7b1fa2", "#04707c", "#b8106f", "#4c5c22"];
const jul = () => document.body.dataset.theme === "jul";
const flown = new Set(); // pilar som ritas i 3D i stället för som nummer
const colour = i => (jul() ? JUL_COLOURS : COLOURS)[i % COLOURS.length];
let state = null, seen = null, picked = null, offline = false, elsewhere = false;

const soundLabel = () => {
  const waiting = Sound.on && Sound.ctx?.state !== "running";
  $("sound").textContent = !Sound.on ? "Ljud av" : waiting ? "Klicka för ljud" : "Ljud på";
  $("sound").setAttribute("aria-pressed", Sound.on);
};
for (const e of ["pointerdown", "keydown"]) addEventListener(e, () => Sound.on && Sound.init().then(soundLabel), { capture: true });

/* ---------- Tavlan ---------- */
const SECTORS = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
const NS = "http://www.w3.org/2000/svg";
let radii = null;
const pt = (r, deg) => { const a = deg * Math.PI / 180; return [r * Math.sin(a), -r * Math.cos(a)]; };
const wedge = (r0, r1, mid) => {
  const [a, b, c, d] = [pt(r0, mid - 9), pt(r1, mid - 9), pt(r1, mid + 9), pt(r0, mid + 9)].map(p => p.map(v => v.toFixed(2)).join(" "));
  return `M${a}L${b}A${r1} ${r1} 0 0 1 ${c}L${d}A${r0} ${r0} 0 0 0 ${a}Z`;
};
function drawBoard(r) {
  radii = r;
  const [bull, outer, t0, t1, d0, d1] = r;
  let h = `<circle r="222" fill="#140a1c"/><circle class="f" data-f="MISS" r="221" fill="#140a1c"/>`;
  SECTORS.forEach((n, i) => {
    const mid = i * 18, dark = i % 2 === 0;
    const plain = dark ? "#1e1229" : "#fff1dd", ring = dark ? "var(--ring-a)" : "var(--ring-b)";
    for (const [k, a, b, c] of [["S", outer, t0, plain], ["T", t0, t1, ring], ["S", t1, d0, plain], ["D", d0, d1, ring]])
      h += `<path class="f" data-f="${k}${n}" d="${wedge(a, b, mid)}" style="fill:${c}" stroke="#140a1c" stroke-width="1.3"><title>${label(k + n)}</title></path>`;
    const [x, y] = pt(196, mid);
    h += `<text class="num" x="${x}" y="${y + 1}">${n}</text>`;
  });
  h += `<circle class="f" data-f="25" r="${outer}" style="fill:var(--ring-b)" stroke="#140a1c" stroke-width="1.3"><title>25</title></circle><circle class="f" data-f="BULL" r="${bull}" style="fill:var(--ring-a)" stroke="#140a1c" stroke-width="1.3"><title>Bull</title></circle><g id="board-mode"></g><g id="pins"></g>`;
  $("board").innerHTML = h;
  pinKey = aimKey = ""; $("mode-board").modes = null;
}
const label = f => f === "MISS" ? "Miss" : f === "BULL" ? "Bull" : f === "25" ? "25" : { S: "", D: "Dubbel ", T: "Trippel " }[f[0]] + f.slice(1);
const short = f => f === "MISS" ? "0" : f === "BULL" ? "Bull" : f[0] === "S" ? f.slice(1) : f;
const fieldAt = ([x, y]) => {
  const r = Math.hypot(x, y), [b, o, t0, t1, d0, d1] = radii;
  if (r <= b) return "BULL"; if (r <= o) return "25"; if (r > d1) return "MISS";
  const n = SECTORS[Math.floor(((Math.atan2(x, -y) * 180 / Math.PI + 369) % 360) / 18)];
  return (r >= t0 && r <= t1 ? "T" : r >= d0 ? "D" : "S") + n;
};
const centre = f => {
  if (f === "BULL") return [0, 0];
  if (f === "25") return pt((radii[0] + radii[1]) / 2, 45);
  if (f === "MISS") return pt(214, 135);
  const r = { S: (radii[3] + radii[4]) / 2, T: (radii[2] + radii[3]) / 2, D: (radii[4] + radii[5]) / 2 }[f[0]];
  return pt(r, SECTORS.indexOf(+f.slice(1)) * 18);
};
let pinKey = "", aimKey = "";
function drawPins(turn) {
  const hidden = d => flown.has(d.id) && picked !== d.id && !d.unsure; // numret behövs bara när något ska kontrolleras
  const key = JSON.stringify([turn.map(d => [d.id, d.field, hidden(d)]), picked]);
  if (key === pinKey) return;
  pinKey = key;
  const g = $("pins"), old = new Set([...g.children].map(e => e.dataset.k));
  g.innerHTML = "";
  turn.forEach((d, i) => {
    if (hidden(d) || d.field === "MISS" && !d.mm) return; // en miss utan känt läge ritas inte på en påhittad plats
    let at = d.mm && fieldAt(d.mm) === d.field ? d.mm : centre(d.field);
    const r = Math.hypot(...at);
    if (r > 218) at = at.map(v => v * 218 / r);
    const e = document.createElementNS(NS, "g"), k = d.id + d.field;
    e.setAttribute("class", "pin" + (picked === d.id ? " sel" : ""));
    e.dataset.k = k;
    e.setAttribute("transform", `translate(${at[0]} ${at[1]})`);
    e.innerHTML = `<g ${old.has(k) ? 'style="animation:none"' : ""}><circle r="8.5"/><text y="1">${i + 1}</text></g>`;
    g.append(e);
  });
}
function drawAim(route) {
  const f = route?.[0] ?? "";
  if (f === aimKey) return;
  aimKey = f;
  document.querySelectorAll("#board .aim").forEach(e => e.classList.remove("aim"));
  if (f) document.querySelectorAll(`#board [data-f="${f}"]`).forEach(e => e.classList.add("aim"));
}
$("board").addEventListener("click", e => {
  const f = e.target.closest(".f")?.dataset.f;
  if (f) choose(f);
});
async function choose(f) {
  if (botTurn() && !picked) return;
  if (picked) { const id = picked; picked = null; await post("/correct", { id, field: f }); }
  else if (state?.training ? state.training.phase === "kast" : state?.drill ? !state.drill.done : state?.match && !state.match.full) await post("/dart", { field: f });
  poll();
}

/* Var pilen sitter i mm. Inklickade och rättade pilar saknar läge och hamnar i fältets mitt, lite isär. */
const spot = (d, i) => d.field === "MISS" ? d.mm && Math.hypot(...d.mm) <= 255 ? d.mm : null
  : d.mm && fieldAt(d.mm) === d.field ? d.mm : centre(d.field).map((v, k) => v + [[-3, 1], [3, -1], [0, 3]][i % 3][k]);

/* ---------- Kasten i 3D, över tavlan ---------- */
const boardColours = () => {
  const c = getComputedStyle(document.body), v = n => c.getPropertyValue(n).trim();
  return { ringA: v("--ring-a"), ringB: v("--ring-b"), dark: "#1e1229", light: "#fff1dd", number: v("--paper"), surround: "#140a1c" };
};
const has3D = () => typeof Kast3D !== "undefined" && Kast3D.supported;
const Flight = {
  k: null, box: "", shown: new Set(), air: new Map(), key: "", SNAP: 220,
  /* Lägg duken så att en punkt i mm hamnar på samma ställe i SVG:n under */
  place() {
    const c = $("flight"), m = $("board").getScreenCTM(), r = c.getBoundingClientRect();
    if (!m || !r.width) return false;
    const region = [(r.left - m.e) / m.a, (r.top - m.f) / m.d, r.width / m.a, r.height / m.d], box = JSON.stringify([region, radii]);
    if (!this.k) this.k = new Kast3D(c, { radii, colours: boardColours(), board: false, region });
    else if (box !== this.box) { this.k.setRegion(region); this.k.resize(); }
    if (box !== this.box) this.k.view("platt");
    this.box = box;
    return true;
  },
  throw(e) {
    if (!has3D() || !e.mm || !this.place()) return;
    flown.add(e.id); this.shown.add(e.id);
    this.air.set(e.id, performance.now());
    this.k.throwDart({ id: e.id, mm: e.mm, lean: e.lean, colour: colour(e.player), duration: 700, camera: "platt" });
  },
  /* Tavlan visar alltid rundans pilar. En ny pil flyger in snabbt, för på riktigt sitter den redan där. */
  sync(turn, who) {
    if (!has3D()) return;
    const list = turn.map((d, i) => ({ id: d.id, mm: spot(d, i), lean: d.lean, colour: colour(who) })).filter(d => d.mm), ids = new Set(list.map(d => d.id));
    for (const [id, at] of this.air) if (ids.has(id) || performance.now() - at > 1500) this.air.delete(id);
    if (!list.length) { if (!this.air.size && this.shown.size) this.clear(); return; } // datorns pil är i luften innan den räknas
    const key = JSON.stringify(list);
    if (key === this.key || !this.place()) return;
    this.key = key;
    const fresh = list.filter(d => !this.shown.has(d.id)), fly = seen !== null && fresh.length === 1 ? fresh[0] : null;
    this.k.setDarts(list.filter(d => d !== fly));
    if (fly) this.k.throwDart({ ...fly, duration: this.SNAP, camera: "platt" });
    this.shown = ids;
    flown.clear();
    for (const id of [...ids, ...this.air.keys()]) flown.add(id);
  },
  clear() { this.key = ""; this.shown.clear(); this.air.clear(); flown.clear(); this.k?.clear(); },
};
addEventListener("resize", () => Flight.k && Flight.place());

/* ---------- Repriser ---------- */
let replayTimer = 0;
const replaysOn = () => localStorage.repriser !== "av" && typeof Replay !== "undefined";
const KIND = { score: "", leg: "Vinnande pilen i legget", set: "Vinnande pilen i setet", match: "Matchpilen" };
const asReplay = h => ({
  title: h.kind === "score" ? `${h.score} poäng` : h.kind === "match" ? "Game shot, and the match!" : "Game shot!", player: h.name, colour: colour(h.player),
  darts: h.darts.map((d, i) => d.field === "MISS" ? d : { ...d, mm: spot(d, i) }), clips: h.clips, radii, colours: boardColours(), caption: h.kind === "score" ? h.darts.map(d => label(d.field)).join(", ") : KIND[h.kind],
});
/* Vänta in firandet och visa sedan rundan i slow motion. Ett nytt kast avbryter. */
function replayLast(wait) {
  clearTimeout(replayTimer);
  if (!replaysOn()) return;
  replayTimer = setTimeout(async () => {
    const all = await (await fetch("/highlights")).json().catch(() => []), last = all.at(-1);
    if (!last || picked || document.querySelector("dialog[open]")) return;
    if ($("moment").dataset.kind !== "match") hideMoment();
    Replay.show(asReplay(last));
  }, wait);
}
function stopReplay() { clearTimeout(replayTimer); if (typeof Replay !== "undefined" && Replay.active) Replay.close(); }
async function showReel() {
  const all = await (await fetch("/highlights")).json().catch(() => []);
  if (all.length && typeof Replay !== "undefined") Replay.reel(all.map(asReplay));
}

/* ---------- Siffror och paneler ---------- */
let shown = null, target = null, rollId = 0;
function roll(to, jump) {
  if (to === target && !jump) return;
  target = to;
  const id = ++rollId, from = shown ?? to, start = performance.now(), time = jump || calm.matches ? 0 : 650;
  const step = now => {
    if (id !== rollId) return;
    const k = time ? Math.min(1, (now - start) / time) : 1;
    shown = Math.round(from + (to - from) * (1 - (1 - k) ** 4));
    $("left").textContent = shown;
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
const botTurn = () => { const m = state?.match; return !!(m && !m.finished && m.players[m.current].bot); };
let lastPlayer = null, dartKey = "", tableKey = "";
function render() {
  const m = state.match;
  document.body.dataset.view = m || state.drill || state.training ? "game" : "setup";
  $("game").hidden = !m; $("setup").hidden = !!m || !!state.drill || !!state.training; $("drill").hidden = !state.drill;
  renderCamera();
  if (JSON.stringify(state.radii ?? null) !== render.radii || !radii) {
    render.radii = JSON.stringify(state.radii ?? null);
    drawBoard(state.radii ?? [6.9, 17.1, 97.5, 108.5, 160.3, 171.7]);
  }
  Sound.mood(); soundLabel();
  if (!state.training) Drill.place(state.drill);
  Training.place(state.training);
  if (state.training) { lastPlayer = null; hideMoment(); Training.render(state.training); return; }
  if (state.drill) { lastPlayer = null; hideMoment(); Drill.render(state.drill); return; }
  if (!m) { if (Flight.shown.size) Flight.clear(); if (lastPlayer !== "setup") { lastPlayer = "setup"; Profile.chips(); } hideMoment(); return; }
  const p = m.players[m.current], r = m.rules;
  if (picked && !m.turn.some(d => d.id === picked)) picked = null;
  const mode = m.mode;
  $("game").dataset.mode = mode ?? "501"; $("mode-board").hidden = !mode;
  $("format").textContent = mode ? modeText(m) : `${r.beginner ? "Nybörjarpublik. " : ""}${r.start}${r.double_in ? ", dubbel in" : ""}${r.double_out ? "" : ", rakt avslut"}. Först till ${r.sets > 1 ? `${r.sets} set om ${r.legs} leg` : `${r.legs} leg`}`;
  $("score-line").textContent = mode ? Modes.names[mode] : r.sets > 1 ? `Set ${m.set}, leg ${m.leg}` : `Leg ${m.leg}`;
  $("game").style.setProperty("--pc", colour(m.current));
  const changed = lastPlayer !== `${m.current}/${m.leg}/${m.set}`;
  if (changed) {
    lastPlayer = `${m.current}/${m.leg}/${m.set}`;
    $("name").textContent = p.name;
    $("stage").classList.remove("swap"); void $("stage").offsetWidth; $("stage").classList.add("swap");
  }
  $("name").textContent = p.name;
  if (mode) {
    const h = Modes.headline(m);
    rollId++; shown = target = null;
    if ($("left").textContent !== String(h.big)) $("left").textContent = h.big;
    if ($("route").textContent !== h.label) $("route").innerHTML = `<small>${esc(h.label)}</small>`;
    Modes.render(m, $("mode-board"));
  } else { roll(p.left, changed); if ($("board-mode").firstChild) { $("board-mode").innerHTML = ""; $("mode-board").modes = null; } }
  $("stage").classList.toggle("on-finish", !!m.route);
  $("stage").classList.toggle("bust", m.result === "bust");
  const arrow = `<svg viewBox="0 0 12 12"><path d="M3 1l5 5-5 5"/></svg>`;
  if (!mode) $("route").innerHTML = m.route ? "<small>Gå ut på</small>" + m.route.map(f => `<span>${short(f)}</span>`).join(arrow)
    : !p.opened ? "<small>Behöver en dubbel för att börja</small>" : "";
  const key = JSON.stringify([m.turn, picked, m.score, m.result]);
  if (key !== dartKey) {
    const before = new Set([...document.querySelectorAll(".dart.hit")].map(e => e.dataset.id + e.dataset.f));
    dartKey = key;
    let h = "";
    for (let i = 0; i < Math.max(3, m.turn.length) && i < 3; i++) {
      const d = m.turn[i], bot = d?.id[0] === "b";
      if (!d) { h += `<div class="dart"></div>`; continue; }
      const kind = d.field === "BULL" ? "B" : "TD".includes(d.field[0]) ? d.field[0] : "";
      h += `<button ${bot ? "disabled" : ""} class="dart hit ${kind} ${d.unsure ? "unsure" : ""} ${d.counted ? "" : "extra"} ${picked === d.id ? "sel" : ""} ${before.has(d.id + d.field) ? "" : "in"}" data-id="${d.id}" data-f="${d.field}" aria-label="Pil ${i + 1}: ${label(d.field)}, ${d.points} poäng. Rätta."><b>${short(d.field)}</b><small>${d.unsure ? "osäker, kontrollera" : d.effect ? esc(d.effect) : d.field === "MISS" ? "miss" : m.mode === "zombie" ? "" : d.field[0] === "S" || d.field === "25" ? "enkel" : d.points + " poäng"}</small></button>`;
    }
    if (!mode || mode === "cricket") h += `<div class="sum"><b>${m.result === "bust" ? "0" : m.score}</b><small>${m.result === "bust" ? "bust" : "summa"}</small></div>`;
    $("darts").innerHTML = h;
  }
  Flight.sync(m.turn, m.current);
  drawPins(m.turn); drawAim(mode ? m.aim && [m.aim] : m.route);
  $("edit").hidden = !picked; $("actions").hidden = !!picked;
  if (picked) $("edit-text").textContent = `Klicka på fältet där pil ${m.turn.findIndex(d => d.id === picked) + 1} sitter.`;
  const cam = state.camera, manual = !cam.live;
  const bot = botTurn();
  $("hint").textContent = bot && !offline ? (m.full ? "" : `${p.name} kastar.`) : offline ? "Ingen kontakt med programmet. Starta spelet igen i Terminal."
    : m.finished ? "" : m.mode === "zombie" && m.clock.paused && !m.board.rest ? "Pausat. Tryck på Fortsätt när ni är redo." : m.mode === "zombie" && m.board.rest ? "" : m.mode === "zombie" && m.full ? (manual ? "Rundan är klar. Nästa!" : "Hämta pilarna! Nästa kastar när tavlan är tom.") : m.full ? (manual ? "Rundan är klar." : "Plocka ut pilarna så går turen vidare.")
    : m.turn.some(d => d.unsure) ? "Klicka på pilen med gul ram om den blev fel."
    : manual ? "Klicka på tavlan där pilen sitter." : !cam.ready ? "Töm tavlan så att kameran kan kalibreras." : "";
  $("undo").disabled = !m.can_undo; $("next").disabled = bot && !m.full;
  $("next").textContent = m.mode === "zombie" && m.board.rest ? { fetch: "Pilarna är hämtade", pick: "Hoppa över", done: `Starta runda ${m.board.wave}` }[m.board.rest] : m.players.length > 1 && !(m.result && m.result !== "bust") ? "Nästa spelare" : m.result === "leg" || m.result === "set" ? "Nästa leg" : "Nästa runda";
  const tkey = JSON.stringify([m.players, m.current, m.starter, r.sets, m.board]);
  if (tkey !== tableKey) {
    tableKey = tkey;
    $("game").classList.toggle("many", m.players.length > 5);
    $("table").innerHTML = mode ? Modes.table(m, colour) : m.players.map((q, i) => `<li class="${i === m.current ? "now" : ""}" style="--pc:${colour(i)}"><span class="who">${esc(q.name)}</span><span class="rest">${q.left}</span><span class="facts">${r.sets > 1 ? `<span><b>${q.sets}</b> set</span>` : ""}<span><b>${q.legs}</b> leg</span><span>snitt <b>${q.avg === null ? "–" : q.avg.toFixed(1).replace(".", ",")}</b></span></span></li>`).join("");
  }
  if (m.xp && !$("moment").hidden && $("moment").dataset.kind === "match" && !document.querySelector("#moment .xp")) showXp(m.xp); // först när pilarna är utplockade
  if (m.result === "match" && $("moment").hidden && seen !== null && !(typeof Replay !== "undefined" && Replay.active)) win(m);
  if (m.result !== "match" && $("moment").dataset.kind === "match") hideMoment();
}
$("darts").addEventListener("click", e => {
  const id = e.target.closest(".hit")?.dataset.id;
  if (id) { picked = picked === id ? null : id; render(); }
});
$("edit").addEventListener("click", e => { const f = e.target.dataset.field; if (f) choose(f); });
$("edit-cancel").onclick = () => { picked = null; render(); };
const next = () => post("/next").then(poll), undo = () => post("/undo").then(poll);
$("next").onclick = next; $("undo").onclick = undo;
$("sound").onclick = () => { if (Sound.on && !$("sound").dataset.used && soundWasWaiting) { $("sound").dataset.used = 1; return; } Sound.toggle(); };
let soundWasWaiting = false;
$("sound").addEventListener("pointerdown", () => { soundWasWaiting = $("sound").textContent === "Klicka för ljud"; }, true);
$("full").onclick = () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
$("end").onclick = () => $("confirm").showModal();
$("end-yes").onclick = () => { $("confirm").close(); post("/end").then(poll); };
addEventListener("keydown", e => {
  if (state?.drill) Drill.key(e);
  if (state?.training) Training.key(e);
  if (!state?.match || document.querySelector("dialog[open]") || e.metaKey || e.ctrlKey || e.altKey) return;
  const onButton = e.target.closest?.("button");
  if ((e.key === " " || e.key === "Enter") && !onButton) { e.preventDefault(); if (!state.match.finished) { Stage.ui("go"); next(); } }
  else if (e.key === "Backspace") { Stage.ui("tap"); undo(); }
  else if ("123".includes(e.key) && state.match.turn[e.key - 1]) { picked = state.match.turn[e.key - 1].id; render(); }
  else if (e.key === "Escape") { picked = null; if ($("moment").dataset.kind !== "match") hideMoment(); render(); }
});

/* ---------- Effekter ---------- */
/* Publiken står stilla medan man siktar och hoppar när något händer. */
let jumpTimer = 0;
function jump(time) {
  clearTimeout(jumpTimer);
  document.body.classList.add("jump");
  jumpTimer = setTimeout(() => document.body.classList.remove("jump"), time);
}
function drawCrowd(svg) {
  let s = 41;
  const rnd = () => (s = s * 16807 % 2147483647) / 2147483647, signs = +svg.dataset.crowd;
  svg.innerHTML = [["back", 27, 76, .8], ["front", 20, 104, 1]].map(([row, n, base, size]) => {
    const waves = ["", "", ""];
    for (let i = 0; i < n; i++) {
      const x = (i + .25 + rnd() * .5) * 1600 / n, y = base + rnd() * 14, k = rnd();
      const arm = d => `<path fill="none" stroke-width="13" stroke-linecap="round" d="M${d * 22} 50Q${d * 42} 26 ${d * 36} ${-24 - rnd() * 22}"/>`;
      const hat = k > .88 ? `<path stroke="none" d="M-20-12L0-56L20-12Z"/>` : k > .76 ? `<path stroke="none" d="M-22-8V-40L-9-24L0-44L9-24L22-40V-8Z"/>` : "";
      const santa = jul() && k > .62 ? `<path class="santa" stroke="none" d="M-21-9Q-16-46 12-50Q34-46 38-24Q24-34 16-30Q22-20 21-9Z"/><circle class="fur" stroke="none" cx="38" cy="-20" r="7"/><path class="fur" fill="none" stroke-width="10" stroke-linecap="round" d="M-20-8Q0-16 20-8"/>` : "";
      const sign = row === "back" && i % Math.floor(n / signs) === 2 ? `<g class="placard"><path fill="none" stroke-width="7" d="M34 50V-20"/><path class="sign" stroke="none" d="M-2-54L68-58L70-16L0-14Z"/><text x="34" y="-25">180</text></g>` : "";
      waves[i % 3] += `<g transform="translate(${x.toFixed(0)} ${y.toFixed(0)}) scale(${size})">${sign || (k < .4 ? arm(-1) : "") + (k > .25 && k < .6 ? arm(1) : "")}${santa ? "" : hat}<circle stroke="none" r="22"/>${santa}<path stroke="none" d="M-42 300V52Q-40 26 0 25Q40 26 42 52V300Z"/></g>`;
    }
    return `<g class="${row}">${waves.map((w, i) => `<g data-w="${i}">${w}</g>`).join("")}${row === "front" ? '<path stroke="none" d="M0 112H1600V220H0Z"/>' : ""}</g>`;
  }).join("");
}
/* Utseendet är ett val på den här datorn. Jul byter färger, ringar, publikens mössor och konfettin mot snö. */
function theme(name) {
  document.body.dataset.theme = name === "jul" ? "jul" : "arena";
  localStorage.utseende = document.body.dataset.theme;
  $("title").textContent = jul() ? "Julmatchen" : "Kvällens match";
  document.querySelectorAll("[data-crowd]").forEach(drawCrowd);
  document.querySelectorAll("#names b").forEach((b, i) => b.style.setProperty("--pc", colour(i)));
  tableKey = "";
  Flight.k?.setBoard(radii, boardColours());
}
document.querySelectorAll(".snow i").forEach((e, k) => {
  const w = 760 + 210 * k, flakes = Array.from({ length: 22 }, () => `<circle cx="${(10 + Math.random() * (w - 20)).toFixed(0)}" cy="${(8 + Math.random() * 464).toFixed(0)}" r="${(1 + Math.random() * 2.4).toFixed(1)}" opacity="${(.35 + Math.random() * .45).toFixed(2)}"/>`).join("");
  e.style.background = `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="480" fill="#fff">${flakes}</svg>`)}")`;
});
$("theme").innerHTML = [["arena", "Arena"], ["jul", "Jul"]].map(([v, t]) => `<label><input type="radio" name="theme" value="${v}" ${(localStorage.utseende ?? "arena") === v ? "checked" : ""}><span>${t}</span></label>`).join("");
$("theme").onchange = e => theme(e.target.value);
theme(localStorage.utseende);
function banner(big, text, red) {
  if (!red && big !== 26) jump(2400);
  const b = $("banner");
  b.innerHTML = `${big ? `<b>${big}</b>` : ""}<span>${text}</span>`;
  b.className = "banner" + (red ? " red" : "");
  void b.offsetWidth;
  b.classList.add("show");
}
let momentTimer = 0;
function moment(kind, html, time, confetti, who) {
  clearTimeout(momentTimer);
  const m = $("moment");
  m.hidden = true; m.dataset.kind = kind;
  const w = state?.match;
  m.querySelectorAll(".crowd text").forEach(t => { t.textContent = kind === "180" ? "180" : jul() ? "God jul!" : "Ja!"; });
  if (kind === "180") m.style.removeProperty("--pc"); // gult för alla
  else m.style.setProperty("--pc", colour(who ?? w?.winner ?? w?.current ?? 0));
  m.querySelector(".moment-body").innerHTML = html;
  void m.offsetWidth; m.hidden = false;
  if (confetti && !calm.matches) rain(m.querySelector("canvas"), confetti);
  if (time) momentTimer = setTimeout(hideMoment, time);
}
function hideMoment() { clearTimeout(momentTimer); $("moment").hidden = true; $("moment").dataset.kind = ""; }
$("moment").onclick = e => { if (!e.target.closest("button") && $("moment").dataset.kind !== "match") hideMoment(); };
function rain(canvas, count) {
  const c = canvas.getContext("2d"), w = canvas.width = innerWidth, h = canvas.height = innerHeight;
  const snow = jul(), colours = snow ? ["#fff", "#fff", "#fff", "#ffe39a"] : ["#ffc531", "#fff6ec", "#140a1c", "#2a3be8"];
  const bits = Array.from({ length: count }, (_, i) => ({
    x: Math.random() * w, y: -Math.random() * h, s: 5 + Math.random() * 8, v: (130 + Math.random() * 190) * (snow ? .6 : 1),
    a: Math.random() * 6, r: 2 + Math.random() * 5, d: 20 + Math.random() * 40, c: colours[i % 4],
  }));
  let last = performance.now();
  (function frame(now) {
    if ($("moment").hidden) return c.clearRect(0, 0, w, h);
    const dt = Math.min(.05, (now - last) / 1000); last = now;
    c.clearRect(0, 0, w, h);
    let alive = false;
    for (const b of bits) {
      b.y += b.v * dt; b.a += b.r * dt;
      if (b.y > h + 20) continue;
      alive = true;
      c.save(); c.translate(b.x + Math.sin(b.a) * b.d, b.y); c.rotate(b.a); c.scale(1, Math.cos(b.a * 1.7));
      c.fillStyle = b.c;
      if (snow) { c.setTransform(1, 0, 0, 1, b.x + Math.sin(b.a / 3) * b.d, b.y); c.beginPath(); c.arc(0, 0, b.s / 2, 0, 7); c.fill(); } else c.fillRect(-b.s / 2, -b.s / 3, b.s, b.s * .66);
      c.restore();
    }
    if (alive) requestAnimationFrame(frame);
  })(last);
}
/* Vad matchen gav för nivån. Klickade pilar ger ingenting, och då visas inget. */
function showXp(list) {
  const rows = list.filter(x => x.counts && x.total).map(x => { const up = x.from && x.to.level > x.from.level; return `<li class="${up ? "up" : ""}"><b>${esc(x.name)}</b><span>+${x.total} XP</span><span>${up ? `Ny nivå: ${x.to.level}, ${esc(x.to.title)}` : `Nivå ${x.to.level}`}</span></li>`; });
  if (!rows.length) return;
  document.querySelector("#moment .moment-body .row").insertAdjacentHTML("beforebegin", `<ul class="xp">${rows.join("")}</ul>`);
  if (list.some(x => x.counts && x.from && x.to.level > x.from.level)) Stage.play("tr_level", { at: 1.2, vary: 0 });
}
function win(m) {
  if (m.mode === "zombie") { // alla vinner eller förlorar tillsammans
    const f = Modes.finish(m);
    moment("match", `<h2>${f.title}</h2><h3>${f.text}</h3>${Modes.summary(m)}<div class="row"><button class="next" id="again">${f.won ? "En natt till" : "Försök igen"}</button><button class="quiet" id="new">Ny match</button></div>`, 0, f.won ? 220 : 0);
    $("moment").style.setProperty("--pc", f.colour);
    if (!f.won) $("moment").querySelectorAll(".crowd text").forEach(t => { t.textContent = "Hjälp!"; });
    showXp(m.xp ?? []);
    $("again").onclick = () => { hideMoment(); post("/rematch").then(poll); };
    $("new").onclick = () => { hideMoment(); post("/end").then(poll); };
    return;
  }
  const w = m.players[m.winner];
  const rows = m.mode ? "" : m.players.map(q => `<tr><td>${esc(q.name)}</td>${m.rules.sets > 1 ? `<td>${q.sets}</td>` : ""}<td>${q.legs}</td><td>${q.avg === null ? "–" : q.avg.toFixed(1).replace(".", ",")}</td><td>${q.s180}</td><td>${q.s140}</td><td>${q.s100}</td><td>${q.best_out || "–"}</td></tr>`).join("");
  moment("match", `<h2>Game shot, and the match!</h2><h3>${m.mode === "trerad" ? `Lag ${m.winner % 2 ? "ring" : "kryss"}` : esc(w.name)} vinner</h3>${m.mode ? Modes.summary(m) : `<table><tr><th>Spelare</th>${m.rules.sets > 1 ? "<th>Set</th>" : ""}<th>Leg</th><th>Snitt</th><th>180</th><th>140+</th><th>100+</th><th>Bästa utgång</th></tr>${rows}</table>`}<div class="row"><button class="next" id="again">Revansch</button><button class="quiet" id="new">Ny match</button>${replaysOn() ? `<button class="quiet" id="reel">Höjdpunkter</button>` : ""}<button class="quiet" data-open="profile" data-name="${esc(w.bot ? "" : w.name)}">Statistik</button>${w.bot ? "" : `<button class="quiet" id="regret">Ångra sista pilen</button>`}</div>`, 0, 220);
  showXp(m.xp ?? []);
  $("again").onclick = () => { hideMoment(); post("/rematch").then(poll); };
  $("new").onclick = () => { hideMoment(); post("/end").then(poll); };
  if ($("reel")) $("reel").onclick = showReel;
  if ($("regret")) $("regret").onclick = async () => { hideMoment(); if (state.match.finished) await post("/undo"); await post("/undo"); poll(); };
}
const NAMES = { 26: "Bed and breakfast", 100: "Ton", 180: "Maximum" };
function react(e) {
  const m = state.match;
  if (e.kind === "drill") Drill.react(e);
  if (e.kind.startsWith("train")) Training.react(e);
  if (e.kind === "impact") Sound.impact();
  if (["hit", "throw", "undo", "corrected", "start"].includes(e.kind)) stopReplay();
  if (e.kind === "throw") { Sound.stopSong(.8); hideMoment(); Flight.throw(e); Stage.play("fly_fast", { gain: .9 }); }
  if (e.kind === "undo") { Sound.calm(); Stage.stop(); }
  if (e.kind === "start") {
    hideMoment();
    if (Sound.musicOn) Sound.snippet(Sound.pick("start"), 25);
  }
  if (e.kind === "hit") {
    Sound.stopSong(.8);
    Sound.cutSwell();
    Sound.queue = Sound.queue.filter(q => !q.key.startsWith("require")); // för sent att ropa nu
    const late = flown.has(e.id) && !e.bot && !calm.matches ? Flight.SNAP / 1000 - .02 : 0; // ljudet kommer när pilen sätter sig
    Sound.react(e.crowd, late, 1, e.row);
    if (/nice|cheer|win|steal|bomb/.test(e.crowd)) jump(e.crowd === "nice" ? 1100 : 2200);
    if (/^win/.test(e.crowd) && e.burned >= 3) Sound.react("cheer_big", .9); // äntligen!
    if ($("moment").dataset.kind !== "match") hideMoment();
    const f = e.field;
    Stage.dart(f, late);
    document.querySelectorAll(`#board [data-f="${f}"]`).forEach(p => { if (f !== "MISS") { p.classList.remove("hot"); void p.getBoundingClientRect(); p.classList.add("hot"); } });
  }
  if (e.kind === "infected") Modes.infected(e);
  if (e.kind === "corrected") Sound.play("tick");
  if (e.kind === "total") {
    const s = e.score;
    if (e.mode && !e.result) { Sound.react(e.crowd, .6); return; }
    if (e.mode === "zombie") {
      Sound.react(e.crowd);
      if (e.lost) Stage.play("collapse", { vary: 0 }); else if (Sound.musicOn) Sound.snippet(Sound.pick("match", null), 90, 2.6);
      if (m?.result === "match") win(m);
      return;
    }
    if (e.result && e.result !== "bust") replayLast(e.result === "match" ? 4200 : 3600);
    else if (!e.mode && s >= (m?.rules.beginner ? 100 : 150)) replayLast(s === 180 ? 4600 : 3500);
    if (e.result && e.result !== "bust") {
      Sound.say(e.result, 350);
      Sound.react(e.crowd); // bara efter en rättning, annars kom jublet redan med pilen
      const time = { leg: 45, set: 60, match: 90 }[e.result];
      if (Sound.musicOn) Sound.snippet(Sound.pick(e.result, e.result === "match" ? e.name : null), time, 2.6);
      if (e.result !== "match") {
        const fish = s === 170 ? "<p>The big fish!</p>" : "";
        moment(e.result, `<h2>Game shot!</h2><h3>${esc(e.name)} tar ${e.result === "set" ? "setet" : "leget"}</h3><p>${s} ut på ${e.leg_darts} pilar</p>${fish}`, 5200, e.result === "set" ? 120 : 60, m.players.findIndex(q => q.name === e.name));
      } else if (m?.result === "match") win(m);
      return;
    }
    Sound.say(e.result === "bust" ? "score_0" : `score_${s}`, 950); // låt publiken reagera först
    if (e.result === "bust") { banner("", "Bust!", true); Sound.react(e.crowd, 2.3); return; }
    Sound.react(e.crowd, 2.3); // artiga applåder eller skratt, efter callern
    const big = s >= (m?.rules.beginner ? 80 : 120);
    if (s === 180) {
      moment("180", `<div class="huge"><span>1</span><span>8</span><span>0</span></div><h3>${esc(e.name)}</h3>`, 5000, 130);
    } else if (big) { // samma helskärm som 180, men avskalad: strålkastare och konfetti först från 140
      jump(2800);
      moment(s >= 140 ? "bigger" : "big", `<div class="huge">${[...String(s)].map(c => `<span>${c}</span>`).join("")}</div><h3>${NAMES[s] ?? (s >= 140 ? "Vilken runda!" : s >= 100 ? "Starkt kastat!" : "Grymt kastat!")}</h3>`, s >= 140 ? 3400 : 2600, s >= 140 ? 40 : 0);
    } else if (s >= 100) {
      banner(s, NAMES[s] ?? "");
    } else if (m?.rules.beginner && s >= 50) {
      banner(s, "Bra runda!");
    } else if (s === 26 && e.darts === 3) banner(26, NAMES[26]);
  }
  if (e.kind === "turn") {
    if (e.new_leg) { hideMoment(); Sound.say("game_on", 500); }
    else if (e.require) Sound.say(`require_${e.left}`, 500);
    if (e.new_leg) { if (e.leg + e.set > 2) Sound.chant("klapp", 12, .55); }
    else if (e.hot || e.require && e.burned >= 3) Sound.chant("klapp", 7, .6); // publiken klappar fram en som kämpar
    else if (Sound.heat() > .4 && Math.random() < .3) Sound.chant(Math.random() < .7 ? "a_sing" : "allsang", 9, .8);
  }
}

/* ---------- Matchstart ---------- */
const saved = (() => { try { return JSON.parse(localStorage.match) || {}; } catch { return {}; } })();
let names = saved.names?.length ? saved.names : ["", ""];
let bots = names.map((_, i) => saved.bots?.[i] ?? null), levels = {};
fetch("/levels").then(r => r.json()).then(l => { levels = l; drawNames(); }).catch(() => {});
const rules = { mode: "501", cutthroat: false, jump: false, whole: false, lives: 3, rounds: 8, length: 15, minutes: 5, pace: 2, start: 501, legs: 3, sets: 1, double_in: false, double_out: true, beginner: false, ...saved.rules };
function drawNames(focus) {
  $("names").innerHTML = names.map((n, i) => `<li><b style="--pc:${colour(i)}">${i + 1}</b>${bots[i] ? `<select data-level="${i}" aria-label="Datorns nivå">${Object.entries(levels).map(([k, l]) => `<option value="${k}" ${bots[i] === k ? "selected" : ""}>Datorn: ${esc(l.name)}</option>`).join("")}</select>` : `<input maxlength="16" data-i="${i}" value="${esc(n)}" placeholder="Namn" aria-label="Spelare ${i + 1}" autocomplete="off">`}${i ? `<button type="button" class="quiet" data-up="${i}" aria-label="Flytta upp spelare ${i + 1}">Upp</button>` : ""}${names.length > 1 ? `<button type="button" class="quiet" data-del="${i}" aria-label="Ta bort spelare ${i + 1}">Ta bort</button>` : ""}</li>`).join("");
  $("add-player").disabled = $("add-bot").disabled = names.length >= 8;
  Profile.chips(false);
  if (focus !== undefined) $("names").querySelector(`[data-i="${focus}"]`)?.focus();
}
const readNames = () => { $("names").querySelectorAll("input").forEach(i => { names[i.dataset.i] = i.value; }); Profile.chips(false); };
$("names").addEventListener("input", readNames);
$("names").addEventListener("change", e => { if (e.target.dataset.level) bots[e.target.dataset.level] = e.target.value; });
$("names").addEventListener("click", e => {
  const { up, del } = e.target.dataset;
  if (up) { const i = +up; [names[i - 1], names[i]] = [names[i], names[i - 1]]; [bots[i - 1], bots[i]] = [bots[i], bots[i - 1]]; drawNames(); }
  if (del) { names.splice(+del, 1); bots.splice(+del, 1); drawNames(); }
});
$("add-bot").onclick = () => {
  const empty = names.findLastIndex((n, i) => !bots[i] && !n.trim()), i = empty > 0 ? empty : names.length; // ta en tom plats om det finns en
  names[i] = "Datorn"; bots[i] = localStorage.niva in levels ? localStorage.niva : Object.keys(levels)[1];
  drawNames();
};
$("add-player").onclick = () => { bots.push(null); names.push(""); drawNames(names.length - 1); };
document.querySelectorAll(".seg[data-rule]").forEach(s => {
  const rule = s.dataset.rule;
  s.innerHTML = s.dataset.options.split(",").map(o => {
    const [v, text = v] = o.split(":");
    return `<label><input type="radio" name="${rule}" value="${v}" ${String(rules[rule]) === v ? "checked" : ""}><span>${text}</span></label>`;
  }).join("");
  s.onchange = e => { rules[rule] = rule === "mode" ? e.target.value : JSON.parse(e.target.value); if (rule === "mode") showMode(); };
});
const ABOUT = {
  501: "", cricket: "Stäng 20 till 15 och bull med tre märken var. Extra träffar ger poäng tills motståndarna också har stängt.",
  clock: "Träffa 1 till 20 i ordning och avsluta med bull. Först runt vinner.",
  killer: "Alla får ett eget nummer. Träffa ditt för att bli killer, och ta sedan de andras liv genom att träffa deras. Välj om bara dubblar räknas eller hela fältet. Varje träff tar ett liv.",
};
function showMode() {
  document.querySelectorAll("[data-for]").forEach(e => { e.hidden = !e.dataset.for.split(" ").includes(rules.mode); });
  $("mode-about").textContent = ABOUT[rules.mode] ?? Modes.about(rules.mode); $("setup-error").textContent = "";
}
showMode();
const modeText = m => [m.rules.beginner ? "Nybörjarpublik" : "", m.rules.cutthroat ? "Cutthroat" : "", m.rules.jump ? "Dubbel och trippel hoppar" : "", ["killer", "limbo"].includes(m.mode) ? `${m.rules.lives} liv` : "", m.mode === "killer" && m.rules.whole ? "Hela fältet räknas" : "", m.mode === "derby" ? `Först till ${m.rules.length} steg` : "", m.mode === "zombie" ? `${m.rules.minutes ? `${m.rules.minutes} minuter` : "Oändlig natt"}, ${["lugna", "lagom", "tuffa"][m.rules.pace - 1]} zombier` : ""].filter(Boolean).join(". ");
$("replays").innerHTML = [["på", "På"], ["av", "Av"]].map(([v, t]) => `<label><input type="radio" name="replays" value="${v}" ${(localStorage.repriser ?? "på") === v ? "checked" : ""}><span>${t}</span></label>`).join("");
$("replays").onchange = e => { localStorage.repriser = e.target.value; };
$("setup-form").onsubmit = async e => {
  e.preventDefault();
  readNames();
  let robots = 0;
  const many = bots.filter(Boolean).length > 1, list = names.map((n, i) => bots[i] ? "Datorn" + (many ? ` ${++robots}` : "") : n.trim() || `Spelare ${i + 1}`);
  if (["killer", "erovra", "derby", "limbo", "trerad"].includes(rules.mode) && list.length < 2) { $("setup-error").textContent = `${Modes.names[rules.mode]} behöver minst två spelare. Lägg till en spelare eller datorn.`; return; }
  localStorage.match = JSON.stringify({ names, rules, bots });
  const level = bots.find(Boolean); if (level) localStorage.niva = level;
  Flight.clear();
  await Sound.init();
  if (!await post("/start", { names: list, rules, mode: rules.mode, bots })) $("setup-error").textContent = "Matchen gick inte att starta. Kontrollera spelarna.";
  poll();
};

/* ---------- Menyn under matchen ---------- */
const Menu = {
  bar: document.querySelector("#game header"), timer: 0,
  show(ms) { this.bar.classList.add("show"); clearTimeout(this.timer); this.timer = ms ? setTimeout(() => this.bar.classList.remove("show"), ms) : 0; },
};
document.addEventListener("pointermove", e => {
  const over = e.clientY < 24 || Menu.bar.contains(e.target);
  if (over) Menu.show(0);
  else if (!Menu.timer && Menu.bar.classList.contains("show")) Menu.show(500);
});
document.documentElement.addEventListener("pointerleave", () => { if (Menu.bar.classList.contains("show")) Menu.show(900); });
new MutationObserver(() => { if (!$("game").hidden) Menu.show(3500); }).observe($("game"), { attributes: true, attributeFilter: ["hidden"] });

/* ---------- Kamera ---------- */
let camSeen = false, camLost = 0;
function renderCamera() {
  const c = state.camera, chip = $("camera-chip");
  const ok = c.live && c.ready && !["blocked", "unsure"].includes(c.status);
  chip.classList.toggle("ok", ok);
  chip.lastElementChild.textContent = !c.live ? "Ingen kamera" : !c.ready ? "Kalibrerar" : c.status === "blocked" ? "Kameran är skymd" : "Kamera";
  // Menyn med kamerastatusen är gömd under spel, så ett fel som håller i sig visas för sig. En hand framför tavlan räknas inte.
  camSeen ||= ok; camLost = ok ? 0 : camLost || Date.now();
  const alert = $("cam-alert"); alert.hidden = !camSeen || ok || Date.now() - camLost < 8000;
  if (!alert.hidden && alert.textContent !== chip.lastElementChild.textContent) alert.textContent = chip.lastElementChild.textContent;
  const text = !c.live ? (c.error || "Ansluter till kameran.") : c.message || (!c.ready ? "Letar efter tavlan. Den ska vara tom." : "Klar. Kontrollera att de gula linjerna följer trådarna och att 20 står rätt.");
  document.querySelectorAll("[data-camera-text]").forEach(e => { if (e.textContent !== text) e.textContent = text; });
}
(async function frames() {
  while (!elsewhere) {
    const img = [...document.querySelectorAll("[data-frame]")].find(i => i.offsetParent);
    if (img && state?.camera.live && !document.hidden) {
      try {
        const r = await fetch(`/frame.jpg?${Date.now()}`);
        if (r.ok) { const url = URL.createObjectURL(await r.blob()), old = img.src; img.src = url; if (old) URL.revokeObjectURL(old); }
      } catch {}
    }
    await new Promise(r => setTimeout(r, 120));
  }
})();
document.addEventListener("click", e => {
  const d = e.target.closest("[data-do],[data-open],[data-close]")?.dataset;
  if (d?.do) post("/" + d.do);
  if (d?.open) { $(d.open).showModal(); if (d.open === "calls") drawCalls(); if (d.open === "drill-new") Drill.open(); if (d.open === "train-new") Training.open(); if (d.open === "profile") Profile.open(d.name); if (d.open === "music") drawSongs(); if (d.open === "learning") Learning.open(); }
  if (d && "close" in d) e.target.closest("dialog").close();
});
document.querySelectorAll("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

/* ---------- Igenkänningen lär sig ---------- */
const Learning = {
  PHASES: { facit: "Letar upp pilspetsarna", "träning": "Tränar", prov: "Jämför med dagens nät", "slutträning": "Tränar det nya nätet klart" },
  async open() {
    clearTimeout(this.timer);
    if (!$("learning").open) return;
    try { const r = await fetch("/learning"); this.draw(await r.json()); } catch { this.body = null; $("learning-body").innerHTML = `<p>Ingen kontakt med programmet.</p>`; }
    this.timer = setTimeout(() => this.open(), 2000);
  },
  draw(d) {
    if (!d) { $("learning-body").innerHTML = `<p>Lärandet är avstängt i det här läget.</p>`; $("learning-row").innerHTML = `<button type="button" class="next" data-close>Klar</button>`; return; }
    const left = Math.max(0, d.every - d.pending);
    const now = d.paused ? "Träningen är pausad medan ni spelar." : d.running ? `${this.PHASES[d.phase] ?? "Förbereder"}. Det tar ungefär en kvart och pausas när någon spelar.`
      : d.error ? "Förra träningen avbröts. Spelet försöker igen senare." : left && d.auto ? `${left} pilar kvar till nästa träning.` : d.auto ? "Tränar när ingen spelar." : "Automatisk träning är avstängd.";
    const say = r => r.passed ? `Nytt nät. Det rättade ${r.won} kast och fick ${r.lost} nya fel.` : `Behöll det gamla nätet. Det nya rättade ${r.won} kast och fick ${r.lost} nya fel, vilket inte är en säker förbättring.`;
    const body = `<p class="l-now">${esc(now)}</p><progress max="${d.every}" value="${Math.min(d.every, d.pending)}" aria-label="Pilar till nästa träning"></progress>
      ${d.runs.length ? `<table class="p-table"><tr><th>Träning</th><th>Osedda kast rätt</th><th>Resultat</th></tr>${d.runs.map(r => `<tr><td>${new Date(r.date).toLocaleDateString("sv-SE", { day: "numeric", month: "short" })}</td><td>${r.old} till ${r.new} av ${r.of}</td><td>${esc(say(r))}</td></tr>`).join("")}</table>` : `<p class="p-dim">Ingen träning har körts än.</p>`}`;
    const row = `<label class="l-auto"><input type="checkbox" id="l-auto" ${d.auto ? "checked" : ""}> Träna automatiskt</label>
      <button type="button" class="quiet" data-learn="now" ${d.running ? "disabled" : ""}>Träna nu</button>${d.active ? `<button type="button" class="quiet" data-learn="back" ${d.running ? "disabled" : ""}>Gå tillbaka till förra nätet</button>` : ""}
      <button type="button" class="next" data-close>Klar</button>`;
    if (this.body !== body) $("learning-body").innerHTML = this.body = body;
    if (this.row !== row) $("learning-row").innerHTML = this.row = row;
  },
};
$("learning").addEventListener("click", async e => { const w = e.target.closest("[data-learn]")?.dataset.learn; if (w) { await post("/learn-" + w); Learning.open(); } });
$("learning").addEventListener("change", async e => { if (e.target.id === "l-auto") { await post("/learn-auto", { on: e.target.checked }); Learning.open(); } });

/* ---------- Egna utrop ---------- */
let recorder = null;
const SOURCE = { egna: "egen inspelning", gemini: "AI-röst", mac: "Macens röst" };
async function drawCalls() {
  await Sound.reload();
  const q = $("calls-find").value.toLowerCase().trim();
  const all = Object.entries(Sound.calls), order = k => (/^(score_180|game_on|leg|set|match|score_0)$/.test(k) ? 0 : k.startsWith("score") ? 1 : 2);
  $("calls-count").textContent = `${all.filter(([, c]) => c.source === "egna").length} egna av ${all.length}`;
  $("calls-list").innerHTML = all.filter(([k, c]) => !q || c.text.toLowerCase().includes(q) || k.split("_")[1] === q)
    .sort((a, b) => order(a[0]) - order(b[0]) || (+b[0].split("_")[1] || 0) - (+a[0].split("_")[1] || 0))
    .map(([k, c]) => `<li data-k="${k}"><span>${esc(c.text)}<small>${/_\d/.test(k) ? k.split("_")[1] + ", " : ""}${SOURCE[c.source] ?? "saknas"}</small></span><button class="quiet" data-a="play">Lyssna</button><button class="quiet" data-a="rec">Spela in</button>${c.source === "egna" ? '<button class="quiet" data-a="del">Ta bort</button>' : ""}</li>`).join("") || "<li>Inget utrop matchar sökningen.</li>";
}
$("calls-find").oninput = drawCalls;
$("calls-list").addEventListener("click", async e => {
  const a = e.target.dataset.a, key = e.target.closest("li")?.dataset.k;
  if (a === "play") Sound.on ? Sound.play(key) : new Audio(`/sound/${key}?${Date.now()}`).play();
  if (a === "del") { await post("/forget", { key }); drawCalls(); }
  if (a !== "rec") return;
  if (recorder) { recorder.stop(); return; }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
  catch { $("calls-count").textContent = "Webbläsaren fick inte använda mikrofonen."; return; }
  const parts = [];
  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = d => parts.push(d.data);
  recorder.onstop = async () => {
    stream.getTracks().forEach(t => t.stop());
    const type = recorder.mimeType.split(";")[0];
    recorder = null;
    await fetch(`/record/${key}`, { method: "POST", headers: { "X-Dart": "1", "Content-Type": type }, body: new Blob(parts) });
    await drawCalls();
    if (Sound.ctx) Sound.play(key);
  };
  recorder.start();
  e.target.textContent = "Stoppa"; e.target.classList.add("rec");
});
$("calls").addEventListener("close", () => recorder?.stop());

/* ---------- Musik ---------- */
const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
async function drawSongs() {
  await Sound.reload();
  const { moments = {}, songs } = Sound.songs;
  $("music-on").checked = Sound.musicOn;
  $("music-list").innerHTML = Object.entries(moments).map(([k, text]) => {
    const list = songs.filter(s => s.moment === k);
    return `<li class="head"><b>${esc(text)}</b><small>mappen ${k}</small></li>` + (list.map(s => `<li data-id="${s.id}"><span>${esc(s.title)}</span><label>Börja vid <input value="${clock(s.start)}" size="5" aria-label="Starttid för ${esc(s.title)}, minuter och sekunder"></label><button class="quiet" data-a="play">${Sound.song?.id === s.id ? "Stoppa" : "Lyssna"}</button></li>`).join("") || `<li><span class="none">Inga låtar än</span></li>`);
  }).join("");
}
$("music-on").onchange = e => { Sound.musicOn = e.target.checked; localStorage.musik = Sound.musicOn ? "på" : "av"; if (!Sound.musicOn && Sound.ctx) Sound.stopSong(.2); };
$("music-level").value = Sound.level;
$("music-level").oninput = e => { Sound.level = +e.target.value; localStorage.bakgrund = Sound.level; };
$("music-list").addEventListener("change", async e => {
  const id = e.target.closest("li")?.dataset.id, t = e.target.value.trim().match(/^(?:(\d+)[:.])?(\d{1,4})$/);
  if (id && t) await post("/music-start", { id, start: 60 * (t[1] ?? 0) + +t[2] });
  drawSongs();
});
$("music-list").addEventListener("click", async e => {
  const id = e.target.closest("li")?.dataset.id;
  if (e.target.dataset.a !== "play") return;
  await Sound.init();
  if (Sound.song?.id === id) Sound.stopSong(.1);
  else { await Sound.reload(); await Sound.snippet(Sound.songs.songs.find(s => s.id === id), 15); }
  drawSongs();
});
$("music").addEventListener("close", () => Sound.stopSong(.3));
$("music-refresh").onclick = drawSongs;

/* ---------- Hämta läget ---------- */
/* Bara en flik åt gången, annars hörs allt dubbelt. Den senast öppnade tar över. */
const tabs = new BroadcastChannel("dartraknare");
tabs.onmessage = () => {
  if (elsewhere) return;
  elsewhere = true;
  Sound.on = false; Sound.ctx?.suspend();
  document.querySelectorAll("dialog[open]").forEach(d => d.close());
  document.body.innerHTML = `<main class="elsewhere"><h1>Spelet är öppet i en annan flik</h1><p>Den här fliken kan stängas.</p><button class="next">Spela här i stället</button></main>`;
  document.querySelector(".elsewhere button").onclick = () => location.reload();
};
tabs.postMessage("öppnad");
let polling = false;
/* Datorn väntar medan en repris visas eller en ruta är öppen */
const busy = () => !!picked || !!document.querySelector("dialog[open]") || typeof Replay !== "undefined" && Replay.active;
async function poll() {
  if (polling || elsewhere) return;
  polling = true;
  try {
    state = await (await fetch(busy() ? "/state?busy=1" : "/state")).json();
    if (elsewhere) return;
    offline = false;
    const fresh = seen === null || state.seq < seen ? [] : state.events.filter(e => e.seq > seen);
    render();
    const was = Stage.watch(state.match), hit = fresh.find(e => e.kind === "hit");
    if (fresh.some(e => /^(hit|turn|total)$/.test(e.kind)) && !fresh.some(e => /^(undo|corrected|start)$/.test(e.kind))) Stage.party(state.match, was, hit?.effect);
    seen = state.seq;
    fresh.forEach(react);
  } catch (e) {
    if (e instanceof TypeError && state) { offline = true; $("hint").textContent = "Ingen kontakt med programmet. Starta spelet igen i Terminal."; if (state.training) Training.render(state.training); }
    else if (!(e instanceof TypeError)) console.error(e);
  }
  polling = false;
}
addEventListener("DOMContentLoaded", () => { drawNames(); soundLabel(); poll(); setInterval(poll, 60); }); // när profil.js är inläst
let lock = null;
const awake = async () => { try { lock = await navigator.wakeLock?.request("screen"); } catch {} };
document.addEventListener("visibilitychange", () => { if (!document.hidden) awake(); });
awake();
