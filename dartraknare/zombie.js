"use strict";
/* Zombieläget: figurerna på tavlan, puben i panelen och ljuden däremellan. Laddas efter lagen.js.
   Servern skickar var varje zombie var vid tiden "at" och hur lång tid hela vägen tar. Rörelsen räknas ut här. */
(() => {
  const esc = Modes.esc, NS_ = "http://www.w3.org/2000/svg", ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const far = 146, near = 38; // mm från mitten: där de kliver in och där puben börjar
  const place = (z, t) => z.kind === "smitta" ? 1 : Math.min(1, z.p + Math.max(0, t - z.at) / z.walk); // "at" i framtiden: fryst
  const left = (z, t) => Math.max(0, z.at - t) + (1 - place(z, t)) * z.walk;
  const last = (b, t) => b.length !== null && t >= b.length; // tiden är ute, men de som är kvar går vidare

  /* ---------- Figurerna: gamla stamgäster, ungefär 30 mm höga ---------- */
  const SHIRTS = ["#e4572e", "#3d5afe", "#c2188b", "#f2b632", "#7c4dff", "#00909e"];
  const hat = `<path class="z-hat" d="M-8.500 -14Q-6 -26 8 -23L14 -15L8 -17L8.500 -13Z"/><path class="z-fur" d="M-9 -13.500Q0 -17.500 9 -13"/><circle class="z-fur" cx="14" cy="-14" r="1.800"/>`;
  const extra = {
    vanlig: `<path class="z-hair" d="M-6 -17L-4 -21L-1 -18L2 -22L4 -17"/>`,
    snabb: `<path class="z-band" d="M-7 -13.500Q0 -16.500 7 -13.500M7 -13.500L13 -17M7 -13.500L13 -12"/>`,
    stor: `<path class="z-pint" d="M13 -13H20L19 -3H14Z"/><path class="z-foam" d="M12.500 -13.500H20.500"/>`,
    jatte: `<path class="z-crown" d="M-8 -16L-9 -25L-4 -20L0 -27L4 -20L9 -25L8 -16Z"/>`,
  };
  const SIZE = { vanlig: 1.25, snabb: 1.2, stor: 1.5, jatte: 1.9 };
  function figure(z) {
    const big = z.kind === "stor" || z.kind === "jatte";
    return `<g class="z-fig" style="--shirt:${SHIRTS[z.id % SHIRTS.length]};--step:${{ snabb: .32, stor: .95, jatte: 1.2 }[z.kind] ?? .7}s">
      <path class="z-leg a" d="M-3.500 7L-5 16"/><path class="z-leg b" d="M3.500 7L5 16"/>
      <path class="z-arm" d="M-6 -1L-14 -6M6 -1L14 -7"/>
      <path class="z-body" d="${big ? "M-8 -4Q0 -8 8 -4Q14 4 9 10Q0 13 -9 10Q-14 4 -8 -4Z" : "M-7 -4Q0 -7 7 -4L7 8L4 10L1 7L-2 10L-7 8Z"}"/>
      <circle class="z-head" cy="-11" r="7.500"/><circle class="z-eye" cx="-3" cy="-12" r="2.700"/><circle class="z-eye" cx="3.500" cy="-12" r="2"/>
      <circle class="z-pupil" cx="-2.500" cy="-11.500" r="1"/><circle class="z-pupil" cx="3" cy="-12.300" r=".9"/><path class="z-mouth" d="M-4 -6.500L-2 -7.500L0 -6L2 -7.500L4 -6.500"/>
      ${extra[z.kind] ?? ""}${document.body.dataset.theme === "jul" && z.kind !== "jatte" ? hat : ""}</g>`;
  }
  const pips = z => z.max < 2 ? "" : z.max > 6 ? `<g class="z-bar" transform="translate(0 19)"><rect x="-15" y="-3" width="30" height="6" rx="2"/><rect class="on" x="-15" y="-3" width="${(30 * z.hp / z.max).toFixed(1)}" height="6" rx="2"/></g>` : `<g class="z-pips" transform="translate(${-(z.max - 1) * 3} 19)">${Array.from({ length: z.max }, (_, i) => `<circle cx="${i * 6}" r="2.500" class="${i < z.hp ? "" : "gone"}"/>`).join("")}</g>`;
  /* ---------- Saker på lediga fält ---------- */
  const THINGS = {
    skold: ["Sköld", `<path class="i-a" d="M0 -12L10 -8V1Q9 9 0 13Q-9 9 -10 1V-8Z"/><path class="i-b" d="M0 -12V13Q-9 9 -10 1V-8Z"/>`],
    is: ["Frys", `<path class="i-i" d="M0 -13V13M-11 -6.500L11 6.500M-11 6.500L11 -6.500M-4 -11L0 -7L4 -11M-4 11L0 7L4 11"/>`],
  };
  /* ---------- Belöningarna mellan rundorna: fyra stora fält och bull. Samma ordning som QUARTERS i zombie.py ---------- */
  const ICONS = {
    ...Object.fromEntries(Object.entries(THINGS).map(([k, v]) => [k, v[1]])),
    skada: `<g transform="rotate(45)"><path d="M-3 6V-12L0 -16.500L3 -12V6Z" fill="#fff6ec" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><rect x="-7.500" y="5" width="15" height="3.600" rx="1.500" fill="#d3222a" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><rect x="-1.900" y="8.600" width="3.800" height="6.500" rx="1.500" fill="#140a1c"/></g>`,
    aska: `<path class="i-y" d="M3 -14L-9 2H-1L-4 14L9 -3H1Z"/>`,
    liv: `<path class="i-r" d="M0 12Q-13 2 -12 -5T-6 -11Q-1 -11 0 -6Q1 -11 6 -11T12 -5Q13 2 0 12Z"/>`,
    krit: `<polygon points="0.0,-15.5 3.2,-11.0 8.4,-13.0 8.7,-7.5 14.1,-6.4 11.4,-1.6 15.3,2.2 10.4,4.8 11.7,10.2 6.2,9.6 4.4,14.9 0.0,11.5 -4.4,14.9 -6.2,9.6 -11.7,10.2 -10.4,4.8 -15.3,2.2 -11.4,-1.6 -14.1,-6.4 -8.7,-7.5 -8.4,-13.0 -3.2,-11.0" fill="#fff6ec" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><text x="-0.5" y="0.5" font-size="17" style="fill:#d3222a;stroke:none;text-anchor:middle;dominant-baseline:central;pointer-events:none;font:italic 900 17px 'Avenir Next Condensed'">×3</text>`,
    kedja: `<g transform="translate(-8.5 6) scale(0.82)"><circle r="9" fill="#a6d64a" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><path d="M-5.500 -3l3.500 3.500M-2 -3l-3.500 3.500M2 -3l3.500 3.500M5.500 -3l-3.500 3.500" fill="none" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><path d="M-3 5Q0 3 3.500 5" fill="none" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></g><g transform="translate(8.5 6) scale(0.82)"><circle r="9" fill="#a6d64a" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><circle cx="-3.200" cy="-1.500" r="2.900" fill="#fff6ec" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><circle cx="3.600" cy="-1.500" r="2.200" fill="#fff6ec" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><path d="M-3 5Q0 3 3.500 5" fill="none" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></g><path d="M-9 -5Q0 -17 7 -8" fill="none" stroke="#140a1c" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><path d="M10.500 -3.500L10.500 -11L3 -7Z" fill="#140a1c"/>`,
    spridning: `<path d="M-15.1 -7.2A24 24 0 0 1 -5.4 -11.9L-1.3 5.7A6 6 0 0 0 -3.8 6.8Z" fill="#ffc531" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><path d="M5.4 -11.9A24 24 0 0 1 15.1 -7.2L3.8 6.8A6 6 0 0 0 1.3 5.7Z" fill="#ffc531" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><path d="M-5.4 -11.9A24 24 0 0 1 5.4 -11.9L1.3 5.7A6 6 0 0 0 -1.3 5.7Z" fill="#d3222a" stroke="#140a1c" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>`,
  };
  const REWARDS = [["skada", "Skada", v => `${1 + v} skada per träff`], ["krit", "Kritisk", v => `${15 * v} % chans till trippel skada`], ["kedja", "Kedja", v => `${20 * v} % chans att träffa en till`], ["spridning", "Spridning", v => `${15 * v} % chans att skada fälten bredvid`]], TOP = 5, COST = 3;
  const TIPS = { skold: "Sköld: stoppar en zombie", is: "Frys: alla står still" };
  const draw = k => `<svg viewBox="-16 -16 32 32" aria-hidden="true">${ICONS[k]}</svg>`;
  function gifts(b) {
    let g = layer.querySelector(".z-gifts");
    if (!["fetch", "pick"].includes(b.rest) || b.over) { if (g && !g.classList.contains("z-gone")) { g.classList.add("z-gone"); setTimeout(() => g.remove(), still() ? 0 : 300); } return; }
    if (g && !g.classList.contains("z-gone")) return;
    g?.remove();
    g = document.createElementNS(NS_, "g");
    g.setAttribute("class", "z-gifts");
    const r0 = Modes.radii()[1], r1 = Modes.radii()[5], d = r => (r * Math.SQRT1_2).toFixed(1);
    g.innerHTML = REWARDS.map(([k], q) => ORDER.map((n, i) => (i + 2) % 20 / 5 >> 0 === q ? `<path class="z-prize ${k}" d="${Modes.sector(n)}"/>` : "").join("")).join("")
      + `<circle class="z-ring" r="166"/><circle class="z-ring" r="103"/><path class="z-cross" d="${[[1, 1], [1, -1], [-1, 1], [-1, -1]].map(([x, y]) => `M${x * d(r0)} ${y * d(r0)}L${x * d(r1)} ${y * d(r1)}`).join("")}"/>`
      + REWARDS.map(([k, name], q) => { const [x, y] = [[0, -1], [1, 0], [0, 1], [-1, 0]][q], r = x ? 96 : 100; return `<g transform="translate(${x * r} ${y * r - 6})"><g transform="translate(0 -18) scale(1.5)">${ICONS[k]}</g><text class="z-word" y="29">${name}</text></g>`; }).join("")
      + `<circle class="z-heart" r="${r0}"/><g transform="scale(${(r0 / 19).toFixed(2)})">${ICONS.liv}</g>`;
    layer.append(g);
  }
  /* Blixten går från puben ut till dem den träffar */
  function bolt(list) {
    const g = document.createElementNS(NS_, "g");
    g.setAttribute("class", "z-bolt");
    g.innerHTML = list.map(n => {
      const a = ORDER.indexOf(+n) * 18 * Math.PI / 180, to = seen.size && [...seen.values()].find(e => +e.n === +n), end = to && !to.sick ? far + (near - far) * to.p : 128;
      const pts = Array.from({ length: 7 }, (_, i) => { const r = 10 + (end - 10) * i / 6, side = i && i < 6 ? (i % 2 ? 9 : -9) : 0; return `${(r * Math.sin(a) + side * Math.cos(a)).toFixed(1)} ${(-r * Math.cos(a) + side * Math.sin(a)).toFixed(1)}`; }).join("L");
      return `<path class="glow" d="M${pts}"/><path d="M${pts}"/>`;
    }).join("");
    layer.append(g);
    setTimeout(() => g.remove(), 700);
    Stage.play("bomb", { vary: 0, rate: 1.6, gain: .8 }); Stage.play("glass", { at: .05, rate: 1.5, gain: .5 });
  }
  /* Det som pilens egenskaper gjorde: skada som sprids, hoppar vidare eller blir kritisk */
  const spot = n => { const a = ORDER.indexOf(+n) * 18 * Math.PI / 180, e = [...seen.values()].find(e => +e.n === +n), r = e && !e.sick ? far + (near - far) * e.p : 128; return [r * Math.sin(a), -r * Math.cos(a)]; };
  function effects(fx) {
    const g = document.createElementNS(NS_, "g"), [x, y] = spot(fx.at);
    g.setAttribute("class", "z-fx");
    g.innerHTML = fx.splash.map(n => { const [u, v] = spot(n); return `<circle class="splash" cx="${u.toFixed(1)}" cy="${v.toFixed(1)}" r="24"/>`; }).join("")
      + fx.chain.map(n => { const [u, v] = spot(n); return `<path class="chain" d="M${x.toFixed(1)} ${y.toFixed(1)}L${u.toFixed(1)} ${v.toFixed(1)}"/><circle class="splash" cx="${u.toFixed(1)}" cy="${v.toFixed(1)}" r="24"/>`; }).join("")
      + (fx.crit ? `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)})"><path class="crit" d="M0 -46L10 -16L40 -26L20 0L44 20L12 17L0 46L-12 17L-44 20L-20 0L-40 -26L-10 -16Z"/><text>×3</text></g>` : "");
    layer.append(g);
    setTimeout(() => g.remove(), 900);
    if (fx.crit) { Stage.play("sign", { vary: 0, rate: 1.4 }); Stage.play("bomb", { gain: .5, rate: 1.7 }); }
    if (fx.chain.length) { Stage.play("glass", { at: .12, rate: 1.6, gain: .6 }); Stage.play("damage", { at: .2 }); }
    else if (fx.splash.length) Stage.play("damage", { at: .1, gain: .7 });
  }
  const slime = `<circle cx="-8" cy="6" r="4"/><circle cx="5" cy="-5" r="6"/><circle cx="8" cy="10" r="3"/><circle cx="-6" cy="-9" r="2.500"/>`;

  /* ---------- Lagret på tavlan. Lever kvar mellan ritningarna så att inget rycker ---------- */
  let layer = null, seen = new Map(), things = new Map(), was = null, clock = { t: 0, at: 0 }, shownT = 0, moanAt = 0, beatAt = 0, chipsAt = 0, match = "";
  function sheet() {
    const under = document.getElementById("board-mode");
    if (!under) return null;
    if (!layer?.isConnected) {
      layer = document.createElementNS(NS_, "g");
      layer.id = "zombies"; layer.setAttribute("aria-hidden", "true");
      under.after(layer);
      seen = new Map(); things = new Map(); was = null;
    }
    return layer;
  }
  function clear() { layer?.remove(); layer = null; seen = new Map(); things = new Map(); was = null; walkers.forEach(e => e.g.remove()); walkers.clear(); shownT = 0; }

  function make(n, z) {
    const g = document.createElementNS(NS_, "g"), sick = z.kind === "smitta";
    g.setAttribute("class", `z ${z.kind}`);
    const a = ORDER.indexOf(+n) * 18 * Math.PI / 180;
    g.innerHTML = `<path class="z-zone" d="${Modes.sector(n)}"/>` + (sick
      ? `<g transform="translate(${(128 * Math.sin(a)).toFixed(1)} ${(-128 * Math.cos(a)).toFixed(1)})"><g class="z-slime">${slime}</g></g><g transform="translate(${(72 * Math.sin(a)).toFixed(1)} ${(-72 * Math.cos(a)).toFixed(1)}) scale(.8)"><g class="z-slime late">${slime}</g></g><g class="z-hp" transform="translate(${(146 * Math.sin(a)).toFixed(1)} ${(-146 * Math.cos(a)).toFixed(1)})"></g>`
      : `<g class="z-at"><g class="z-pop">${figure(z)}</g><g class="z-hp"></g></g>`);
    layer.append(g);
    return { g, n, a, z, sick, zone: g.firstElementChild, at: g.querySelector(".z-at"), hp: g.querySelector(".z-hp"), p: 0, first: true };
  }
  function kill(e, eaten) {
    e.g.classList.add(eaten ? "z-gone" : "z-dead");
    setTimeout(() => e.g.remove(), still() ? 0 : 800);
  }

  /* Lägger ut och tar bort saker, och visar skölden runt puben */
  function loot(b, t) {
    const alive = new Set();
    for (const [n, x] of Object.entries(b.loot)) {
      alive.add(x.id);
      let g = things.get(x.id);
      if (!g) {
        const a = ORDER.indexOf(+n) * 18 * Math.PI / 180;
        g = document.createElementNS(NS_, "g");
        g.setAttribute("class", `z-loot ${x.kind}`);
        g.innerHTML = `<path class="z-gift" d="${Modes.sector(n)}"/><g transform="translate(${(126 * Math.sin(a)).toFixed(1)} ${(-126 * Math.cos(a)).toFixed(1)})"><g class="z-pop"><circle class="z-disc" r="19"/>${THINGS[x.kind][1]}</g></g>`;
        layer.append(g); things.set(x.id, g);
        if (was) Stage.play("claim", { gain: .5, pan: .6 * Math.sin(a) });
      }
      g.classList.toggle("late", x.until - t < 8);
    }
    for (const [id, g] of things) if (!alive.has(id)) { things.delete(id); g.classList.add("z-gone"); setTimeout(() => g.remove(), still() ? 0 : 350); }
    let ring = layer.querySelector(".z-ward");
    if (b.shield && !ring) {
      ring = document.createElementNS(NS_, "circle");
      ring.setAttribute("class", "z-ward"); ring.setAttribute("r", "30"); layer.append(ring);
    } else if (!b.shield && ring) ring.remove();
  }
  function banner(text) {
    layer.querySelector(".z-banner")?.remove();
    const g = document.createElementNS(NS_, "g");
    g.setAttribute("class", "z-banner");
    g.innerHTML = `<rect x="-150" y="-31" width="300" height="62" rx="6"/><text>${text}</text>`;
    layer.append(g);
    setTimeout(() => g.remove(), 2400);
  }
  /* Det som hänt sedan förra ritningen */
  function news(b, t) {
    const now = { wave: b.wave, shield: b.shield, last: last(b, t), on: t >= b.from, bolts: b.bolts, fx: b.fx.n, rest: b.rest, taken: b.players.reduce((n, p) => n + p.loot, 0), sick: b.sick };
    if (was && !b.over) {
      if (now.bolts > was.bolts && b.bolt.length) bolt(b.bolt);
      if (now.fx > was.fx) effects(b.fx);
      if (was.rest && !now.rest) Stage.play("closed", { vary: 0 });
      if (now.wave && now.on && !was.on) { banner(`Runda ${now.wave}`); Stage.play("z_moan", { gain: .8, rate: .85 }); }
      if (now.wave && now.wave > was.wave) { banner(`Runda ${now.wave - 1} klar!`); Stage.play("sign", { vary: 0 }); Sound.react(now.wave % 5 === 1 ? "cheer_big" : "cheer", .2); }
      if (now.last && !was.last) { banner("Sista striden"); Stage.play("slam", { vary: 0 }); Stage.play("z_moan", { gain: .9, rate: .8 }); }
      if (now.shield < was.shield) { Stage.play("shield_3", { vary: 0 }); Stage.play("shoved", { at: .1 }); Sound.react("nice_big", .2); }
    }
    was = now;
  }

  function frame() {
    requestAnimationFrame(frame);
    const m = typeof state !== "undefined" && state?.match;
    if (!m || m.mode !== "zombie" || !m.clock) { if (layer) clear(); return; }
    if (!sheet()) return;
    const now = performance.now(), run = !m.clock.paused && !m.finished;
    if (m.clock.t < clock.t - .5) { clear(); sheet(); } // ny match
    if (m.clock.t !== clock.t) clock = { t: m.clock.t, at: now };
    shownT = Math.max(Math.min(shownT, clock.t + .15), clock.t + (run ? Math.min(.15, (now - clock.at) / 1000) : 0));
    const t = m.finished && m.board.length ? Math.min(shownT, m.clock.t) : shownT, fields = m.board.fields;
    layer.classList.toggle("paused", !run && !m.board.rest); layer.classList.toggle("frozen", m.board.frozen > t);
    news(m.board, t);
    loot(m.board, t);
    const alive = new Set();
    for (const [n, z] of Object.entries(fields)) {
      alive.add(z.id);
      let e = seen.get(z.id);
      if (!e) seen.set(z.id, e = make(n, z));
      if (e.first || e.z.hp !== z.hp) {
        e.hp.innerHTML = pips(z);
        if (!e.first && z.hp < e.z.hp) { e.g.classList.remove("z-hit"); void e.g.getBoundingClientRect(); e.g.classList.add("z-hit"); }
      }
      e.z = z;
      if (e.sick) { e.first = false; continue; }
      const p = place(z, t);
      e.p = e.first ? p : e.p + (p - e.p) * (Math.abs(p - e.p) > .01 ? .14 : 1); // en knuff glider, vanlig gång följer exakt
      e.first = false;
      const r = far + (near - far) * e.p, s = SIZE[z.kind] * (1 - .22 * e.p);
      e.at.setAttribute("transform", `translate(${(r * Math.sin(e.a)).toFixed(2)} ${(-r * Math.cos(e.a)).toFixed(2)}) scale(${s.toFixed(3)})`);
      e.zone.style.opacity = (.14 + .34 * e.p).toFixed(3);
      e.g.classList.toggle("close", p > .75);
    }
    for (const [id, e] of seen) if (!alive.has(id)) { seen.delete(id); kill(e, !e.sick && fields[e.n]?.kind === "smitta"); }
    gifts(m.board);
    street(m.board, t);
    panel(m, t, now);
    if (run && m.clock.t > 0) sound(m, t, now);
  }

  /* ---------- Panelen: gatan till puben. Avståndet är tiden som är kvar, så längst fram är mest bråttom ---------- */
  const windows = n => Array.from({ length: n }, (_, i) => n > 5 ? [4 + (i % 5) * 44, i < 5 ? 62 : 130, .8] : i < 3 ? [12 + i * 74, 58, 1.18] : [49 + (i - 3) * 74, 134, 1.18]);
  const DOOR = 700, EDGE = 62, FAR = 60, GAP = 108; // var puben börjar, vänsterkanten, sekunder som ryms, minsta avstånd mellan skyltarna
  const steps = (z, t) => (1 - place(z, t)) * z.walk; // som left, men frysta backar inte
  let walkers = new Map();
  function street(b, t) {
    const road = document.querySelector("#mode-board [data-z-street]");
    if (!road) return;
    const list = Object.entries(b.fields).filter(([, z]) => z.kind !== "smitta").sort((x, y) => steps(x[1], t) - steps(y[1], t));
    const at = list.map(([, z]) => DOOR - (DOOR - EDGE) * Math.min(1, steps(z, t) / FAR)), front = Math.min(3, list.length);
    for (let i = 1; i < front; i++) at[i] = Math.min(at[i], at[i - 1] - GAP); // skyltarna får inte täcka varandra
    for (let i = front - 1; i >= 0; i--) at[i] = Math.max(at[i], EDGE + (front - 1 - i) * GAP);
    const alive = new Set();
    list.forEach(([n, z], i) => {
      alive.add(z.id);
      let e = walkers.get(z.id);
      const near = i < front, big = near ? { stor: 4, jatte: 4.3 }[z.kind] ?? 3.4 : 1.7, y = near ? 366 : 318;
      if (!e) {
        const g = document.createElementNS(NS_, "g");
        g.setAttribute("class", `z-walker new ${z.kind}`);
        setTimeout(() => g.classList.remove("new"), 600);
        g.innerHTML = `<g class="z-body-at"><g class="z-pop">${figure(z)}</g></g><g class="z-tag"><rect x="-46" y="-38" width="92" height="70" rx="8"/><text y="-1">${n}</text><g class="z-hp" transform="translate(0 -96) scale(2.5)"></g></g>`;
        walkers.set(z.id, e = { g, x: at[i], s: big, y, body: g.children[0], hp: g.querySelector(".z-hp"), tag: g.children[1], shown: "" });
      }
      const slow = still() ? 1 : .12;
      e.x += (at[i] - e.x) * slow; e.s += (big - e.s) * slow; e.y += (y - e.y) * slow;
      e.g.setAttribute("transform", `translate(${e.x.toFixed(1)} ${e.y.toFixed(1)})`);
      e.body.setAttribute("transform", `scale(${e.s.toFixed(3)})`);
      e.tag.setAttribute("transform", `translate(0 ${(-({ jatte: 27, stor: 20 }[z.kind] ?? 24) * e.s - 38).toFixed(1)})`);
      e.g.classList.toggle("back", !near);
      e.g.classList.toggle("close", left(z, t) < 12);
      if (e.hits !== z.hp) { e.hits = z.hp; e.hp.innerHTML = pips(z); }
      if (e.g.parentNode !== road) road.append(e.g); // panelen ritas om vid varje träff, figurerna följer med
    });
    for (const [id, e] of walkers) if (!alive.has(id)) {
      walkers.delete(id);
      if (e.g.parentNode !== road) road.append(e.g);
      e.g.classList.add(e.x > DOOR - 25 && !e.g.classList.contains("back") ? "z-gone" : "z-dead");
      setTimeout(() => e.g.remove(), still() ? 0 : 800);
    }
    road.classList.toggle("frozen", b.frozen > t);
    road.closest("svg").querySelector(".z-calm").style.display = list.length ? "none" : "";
  }
  const record = m => { try { return JSON.parse(localStorage.zombieRekord ?? "{}")[m.rules.pace] ?? 0; } catch { return 0; } };
  const icon = k => `<svg viewBox="-16 -16 32 32" aria-hidden="true">${THINGS[k][1]}</svg>`;
  function view(m) {
    const b = m.board;
    const sick = Object.keys(b.fields).filter(n => b.fields[n].kind === "smitta");
    if (b.rest && !b.over) {
      const last = m.turn.at(-1)?.effect ?? "", next = esc(m.players[(m.current + (b.stay ? 0 : 1)) % m.players.length].name);
      const [title, text] = { fetch: [`Runda ${b.wave - 1} klar!`, `Hämta pilarna. Sedan väljer ${next} belöningar.`], pick: [`Kasta ${["", "en pil till", "två pilar till", "tre pilar"][b.picks]}`, "Tre poäng ger en ny nivå. Dubbel ger 2 poäng, trippel 3."], done: ["Hämta pilarna", `Runda ${b.wave} börjar strax efteråt.`] }[b.rest];
      return `<div class="z-panel resting ${b.rest}"><div class="z-top"><h3>${title}</h3><p>${text}</p></div>${b.rest === "fetch" ? "" : `<ul>${REWARDS.map(([k, word, what]) => {
        const have = b.skills[k] ?? 0, got = have >= TOP ? COST : (b.points[k] ?? 0) % COST;
        return `<li class="${last.startsWith(word) ? "up" : ""}"><span class="z-key ${k}">${draw(k)}</span><b>${word}</b><span>${what(have)}</span><span class="z-now">Nivå ${have}</span><span class="z-level" role="img" aria-label="Nivå ${have}, ${have >= TOP ? "högsta" : `${got} av ${COST} poäng till nästa`}">${have >= TOP ? "Max" : Array.from({ length: COST }, (_, n) => `<i class="${n < got ? "on" : ""}"></i>`).join("")}</span></li>`;
      }).join("")}<li class="${/liv/.test(last) ? "up" : ""}"><span class="z-key liv">${draw("liv")}</span><b>Bull</b><span>Ett extra liv</span><span class="z-lives">${b.limit - b.sick} liv</span></li></ul>`}</div>`;
    }
    const lying = Object.entries(b.loot)[0];
    return `<div class="z-panel" data-over="${b.over ?? ""}">
      <svg class="z-pub" viewBox="0 0 1000 470" preserveAspectRatio="xMidYMax meet" role="img" aria-label="${b.limit - b.sick} av ${b.limit} liv kvar${sick.length ? `. Smittade fält: ${sick.join(", ")}` : ""}">
        <circle class="z-sun" cx="560" cy="290" r="84"/>
        <path class="z-far" d="M-900 330V262H-700V230H-520V270H-300L-240 236L-180 270V250H-90V280H0V250L60 220L120 250V235H190V260H270V210H330V255L390 225L450 255V240H560V265H700V232H1080V262H1240V226H1420V270H1900V330Z"/>
        <path class="z-road" d="M-900 330H1900V900H-900Z"/><path class="z-line" d="M-900 458H1900"/>
        <text class="z-calm" x="${(EDGE + DOOR) / 2}" y="386">Lugnt just nu</text>
        <g transform="translate(748 168)"><path class="z-roof" d="M-14 44L18 4H206L238 44Z"/><rect class="z-house" x="-4" y="44" width="232" height="192"/><rect class="z-sign" x="18" y="12" width="188" height="28" rx="3"/><text class="z-name" x="112" y="27">THE LAST LEG</text>
        ${windows(b.limit).map(([x, y, k], i) => { const n = sick[i - (b.limit - b.sick)]; return `<g class="z-win ${n ? "sick" : "lit"}" transform="translate(${x} ${y}) scale(${k})"><rect width="48" height="58" rx="3"/>${n ? `<path class="z-plank" d="M-4 14L52 46M-4 46L52 14"/><text x="24" y="31">${n}</text>` : `<path d="M24 0V58M0 28H48"/>`}</g>`; }).join("")}</g>
        <g data-z-street></g>
      </svg>
      <div class="z-time"><b data-z-left></b><span data-z-clock></span></div>
      <ul class="z-kit" aria-label="Det ni har">${b.combo === null ? "" : `<li class="combo" aria-label="Kombo ${b.combo} av 4"><span class="z-links">${[0, 1, 2, 3].map(i => `<svg viewBox="-16 -16 32 32" class="${i < b.combo ? "on" : ""}" aria-hidden="true">${ICONS.aska}</svg>`).join("")}</span></li>`}${b.length === null ? REWARDS.map(([k, word]) => `<li class="z-stat ${k}${b.skills[k] ? "" : " none"}" aria-label="${word} nivå ${b.skills[k] ?? 0}">${draw(k)}<b>${b.skills[k] ?? 0}</b></li>`).join("") : ""}${b.shield ? `<li aria-label="${plural(b.shield, "sköld", "sköldar")}">${icon("skold")}${b.shield > 1 ? `<b>${b.shield}</b>` : ""}</li>` : ""}<li data-z-ice hidden>${icon("is")}<span></span></li></ul>
      ${lying ? `<p class="z-tip"><b>${lying[0]}</b>${TIPS[lying[1].kind]}</p>` : ""}
      <button type="button" class="quiet z-pause" data-z-pause></button></div>`;
  }
  function panel(m, t, now) {
    const el = document.querySelector("#mode-board .z-panel");
    if (!el || el.classList.contains("resting") || now < chipsAt && el.dataset.ready) return;
    chipsAt = now + 200; el.dataset.ready = 1;
    const b = m.board, end = last(b, t), part = b.length === null ? 0 : Math.min(end && !m.finished ? .92 : 1, t / b.length), night = part * 360, set = (q, v) => { const x = el.querySelector(q); if (x.textContent !== v) x.textContent = v; };
    el.style.setProperty("--dawn", part.toFixed(3));
    set("[data-z-left]", m.clock.paused && !m.finished ? "Paus" : b.length === null ? `Runda ${b.wave}` : end ? `${b.left} kvar` : mmss(Math.ceil(b.length - t)));
    el.classList.toggle("wide", b.length === null || end);
    const rest = b.from - t;
    set("[data-z-clock]", b.length === null ? (rest > 0 ? `börjar om ${Math.ceil(rest)} s` : `${b.left} kvar`) : end && !m.finished ? "Sista striden" : m.finished ? `Klockan ${String(Math.floor(night / 60)).padStart(2, "0")}.${String(Math.floor(night % 60)).padStart(2, "0")}` : "till gryning");
    set("[data-z-pause]", m.clock.paused ? "Fortsätt" : "Pausa");
    const ice = el.querySelector("[data-z-ice]"), cold = Math.ceil(b.frozen - t);
    ice.hidden = cold <= 0; if (cold > 0) set("[data-z-ice] span", `${cold} s`);
    el.querySelector("[data-z-pause]").hidden = m.finished;
  }
  document.addEventListener("click", e => { if (e.target.closest?.("[data-z-pause]")) post("/pause").then(poll); });

  /* ---------- Stön från rätt håll, tätare ju fler de är. Hjärtslag när puben är nära att falla ---------- */
  function sound(m, t, now) {
    const walkers = Object.entries(m.board.fields).filter(([, z]) => z.kind !== "smitta");
    if (m.board.rest) { moanAt = 0; return; }
    if (now > moanAt) {
      if (moanAt && walkers.length) {
        const [n, z] = walkers.sort((a, b) => left(a[1], t) - left(b[1], t))[Math.random() < .6 ? 0 : Math.random() * walkers.length | 0];
        Stage.play(Stage.names.z_snarl && place(z, t) > .7 && Math.random() < .6 ? "z_snarl" : "z_moan", { gain: .28 + .5 * place(z, t), pan: .75 * Math.sin(ORDER.indexOf(+n) * 18 * Math.PI / 180), rate: { snabb: 1.2, stor: .85, jatte: .7 }[z.kind] ?? 1, vary: .08 });
      }
      moanAt = now + (2600 + Math.random() * 4200) / (1 + .12 * walkers.length);
    }
    const danger = m.board.limit - m.board.sick <= 2 || last(m.board, t);
    if (danger && now > beatAt) { Sound.play("heartbeat"); beatAt = now + (m.board.limit - m.board.sick <= 1 ? 700 : 1050); }
  }

  /* Anropas från spel.js när ett fält smittas */
  function infected(e) {
    const a = ORDER.indexOf(+e.field) * 18 * Math.PI / 180;
    Stage.play("z_bite", { gain: .95, pan: .7 * Math.sin(a) });
    Sound.react(e.sick >= state.match.board.limit - 1 ? "groan_big" : "groan", .25);
    const w = document.querySelector(".board-wrap");
    if (w && !still()) { w.classList.remove("z-shake"); void w.offsetWidth; w.classList.add("z-shake"); }
  }

  Stage.cues.zombie = (S, b, was, m) => {
    const effect = m.turn.at(-1)?.effect ?? "";
    if (/^Granat/.test(effect)) return S.play("bomb", { vary: 0 });
    if (effect === "Knuff!" || effect === "Alla backar!") return S.play("shoved");
    if (effect === "Alla fryser!") { S.play("glass"); return S.play("glass", { at: .12, rate: .8 }); }
    if (was?.rest && effect) { // en belöning
      S.play("steal"); if (/nivå|liv/.test(effect)) S.play("sign", { at: .15, vary: 0 });
      return S.play(/nivå/.test(effect) ? "closed" : "claim", { at: .2, vary: 0 });
    }
    if (/^\d+ nere!/.test(effect)) { S.play("bomb", { vary: 0, rate: 1.5 }); return S.play("z_die", { at: .15 }); }
    if (effect === "Sköld på puben!") return S.play("shield_3", { vary: 0 });
    if (/kvar$/.test(effect)) { S.play("damage"); return S.play("z_die", { gain: .45, at: .08, rate: .9 }); }
    if (effect === "Fältet räddat!") { S.play("steal"); return S.play("shield_3", { at: .2, vary: 0 }); }
    if (effect) S.play("z_die", { at: .05, rate: /Jätten/.test(effect) ? .7 : 1 });
    if (/Jätten/.test(effect)) S.play("collapse", { at: .35, vary: 0 });
  };

  function finish(m) {
    const b = m.board, won = b.over === "won";
    if (b.length === null) {
      const best = record(m), top = b.wave > best;
      if (top) try { localStorage.zombieRekord = JSON.stringify({ ...JSON.parse(localStorage.zombieRekord ?? "{}"), [m.rules.pace]: b.wave }); } catch { /* utan lagring inget rekord */ }
      return { title: `Ni nådde runda ${b.wave}`, text: `${plural(b.kills, "zombie", "zombier")} nere. ${top && best ? `Nytt rekord! Det gamla var runda ${best}.` : top ? "Det är rekordet att slå." : `Rekordet är runda ${best}.`}`, colour: top ? "#a85400" : "#33520f", won: top };
    }
    return { title: won ? "Solen går upp!" : "Puben föll", text: won ? `Ni höll ställningarna. ${plural(b.kills, "zombie", "zombier")} nere, som mest ${plural(b.worst, "smittat fält", "smittade fält")}.` : `${b.limit} fält smittades. Ni hann få ner ${plural(b.kills, "zombie", "zombier")}.`, colour: won ? "#a85400" : "#33520f", won };
  }

  Modes.add("zombie", {
    name: "Zombienatten",
    about: "Alla mot zombierna. Träffa numret zombien står i innan den når puben. De går även medan ni hämtar pilarna, men gå fram först när alla tre är kastade. Fem smittade fält och puben faller. I Oändlig blir pilarna starkare mellan rundorna.",
    view, board: () => "",
    headline: (m, i) => ({ big: String(m.board.players[i].kills), label: m.board.players[i].kills === 1 ? "zombie nere" : "zombier nere" }),
    facts: (m, i) => [`<b>${m.board.players[i].saves}</b> ${m.board.players[i].saves === 1 ? "fält räddat" : "fält räddade"}`],
    summary: m => [["Zombier", "Räddade fält", "Saker", "Pilar"], i => [m.board.players[i].kills, m.board.players[i].saves, m.board.players[i].loot, m.board.players[i].darts]],
    finish, infected,
  });
  requestAnimationFrame(frame);
})();
