"use strict";
/* Zombieläget: figurerna på tavlan, puben i panelen och ljuden däremellan. Laddas efter lagen.js.
   Servern skickar var varje zombie var vid tiden "at" och hur lång tid hela vägen tar. Rörelsen räknas ut här. */
(() => {
  const esc = Modes.esc, NS_ = "http://www.w3.org/2000/svg", ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const far = 146, near = 38; // mm från mitten: där de kliver in och där puben börjar
  const place = (z, t) => z.kind === "smitta" ? 1 : Math.min(1, z.p + (t - z.at) / z.walk);
  const left = (z, t) => (1 - place(z, t)) * z.walk;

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
  const pips = z => z.max < 2 ? "" : `<g class="z-pips" transform="translate(${-(z.max - 1) * 3} 19)">${Array.from({ length: z.max }, (_, i) => `<circle cx="${i * 6}" r="2.500" class="${i < z.hp ? "" : "gone"}"/>`).join("")}</g>`;
  const slime = `<circle cx="-8" cy="6" r="4"/><circle cx="5" cy="-5" r="6"/><circle cx="8" cy="10" r="3"/><circle cx="-6" cy="-9" r="2.500"/>`;

  /* ---------- Lagret på tavlan. Lever kvar mellan ritningarna så att inget rycker ---------- */
  let layer = null, seen = new Map(), clock = { t: 0, at: 0 }, shownT = 0, moanAt = 0, beatAt = 0, chipsAt = 0, wasSick = 0, match = "";
  function sheet() {
    const under = document.getElementById("board-mode");
    if (!under) return null;
    if (!layer?.isConnected) {
      layer = document.createElementNS(NS_, "g");
      layer.id = "zombies"; layer.setAttribute("aria-hidden", "true");
      under.after(layer);
      seen = new Map();
    }
    return layer;
  }
  function clear() { layer?.remove(); layer = null; seen = new Map(); wasSick = 0; shownT = 0; }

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

  function frame() {
    requestAnimationFrame(frame);
    const m = typeof state !== "undefined" && state?.match;
    if (!m || m.mode !== "zombie" || !m.clock) { if (layer) clear(); return; }
    if (!sheet()) return;
    const now = performance.now(), run = !m.clock.paused && !m.finished;
    if (m.clock.t < clock.t - .5) { clear(); sheet(); } // ny match
    if (m.clock.t !== clock.t) clock = { t: m.clock.t, at: now };
    shownT = Math.max(Math.min(shownT, clock.t + .15), clock.t + (run ? Math.min(.15, (now - clock.at) / 1000) : 0));
    const t = Math.min(shownT, m.board.length), fields = m.board.fields;
    layer.classList.toggle("paused", !run);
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
    panel(m, t, now);
    if (run && m.clock.t > 0) sound(m, t, now);
  }

  /* ---------- Panelen: puben med tio fönster under natthimlen ---------- */
  const WINDOWS = Array.from({ length: 10 }, (_, i) => [152 + (i % 5) * 62, i < 5 ? 122 : 186]);
  function view(m) {
    const b = m.board;
    return `<div class="z-panel" data-over="${b.over ?? ""}">
      <svg class="z-pub" viewBox="0 0 600 270" preserveAspectRatio="xMidYMax meet" role="img" aria-label="Puben har ${b.limit - b.sick} av ${b.limit} fönster kvar">
        <circle class="z-sun" cx="300" cy="210" r="74"/><circle class="z-moon" cx="88" cy="58" r="24"/><circle class="z-bite" cx="98" cy="51" r="21"/>
        <path class="z-far" d="M0 270V214L42 190L84 214V200H112V232H488V196H516V176L548 158L580 176V206H600V270Z"/>
        <path class="z-roof" d="M112 102L148 62H452L488 102Z"/><path class="z-stack" d="M396 62V38H424V62"/><rect class="z-house" x="122" y="102" width="356" height="168"/>
        <rect class="z-sign" x="196" y="70" width="208" height="28" rx="3"/><text class="z-name" x="300" y="85">THE LAST LEG</text>
        ${WINDOWS.map(([x, y], i) => { const lit = i < b.limit - b.sick; return `<g class="z-win ${lit ? "lit" : "sick"}" transform="translate(${x} ${y})"><rect width="48" height="46" rx="3"/><path d="M24 0V46M0 21H48"/>${lit ? "" : `<path class="z-plank" d="M-4 10L52 36M-4 36L52 10"/>`}</g>`; }).join("")}
      </svg>
      <div class="z-time"><b data-z-left></b><span data-z-clock></span></div>
      <button type="button" class="quiet z-pause" data-z-pause></button>
      <p class="z-meter"><b>${b.sick}</b> av ${b.limit} fält smittade</p>
      <ol class="z-next" data-z-next aria-label="Närmast puben"></ol></div>`;
  }
  function panel(m, t, now) {
    const el = document.querySelector("#mode-board .z-panel");
    if (!el || now < chipsAt && el.dataset.ready) return;
    chipsAt = now + 200; el.dataset.ready = 1;
    const part = t / m.board.length, night = part * 360, set = (q, v) => { const x = el.querySelector(q); if (x.textContent !== v) x.textContent = v; };
    el.style.setProperty("--dawn", part.toFixed(3));
    set("[data-z-left]", m.clock.paused && !m.finished ? "Paus" : mmss(Math.ceil(m.board.length - t)));
    set("[data-z-clock]", m.finished ? `Klockan ${String(Math.floor(night / 60)).padStart(2, "0")}.${String(Math.floor(night % 60)).padStart(2, "0")}` : "till gryning");
    set("[data-z-pause]", m.clock.paused ? "Fortsätt" : "Pausa");
    el.querySelector("[data-z-pause]").hidden = m.finished;
    const next = Object.entries(m.board.fields).filter(([, z]) => z.kind !== "smitta").map(([n, z]) => [n, left(z, t), place(z, t)]).sort((a, b) => a[1] - b[1]).slice(0, 4);
    const html = next.map(([n, s, p]) => `<li class="${p > .75 ? "close" : ""}" style="--p:${p.toFixed(2)}"><b>${n}</b><span>${Math.ceil(s)} s</span></li>`).join("") || `<li class="none">Lugnt just nu</li>`;
    const list = el.querySelector("[data-z-next]");
    if (list.dataset.h !== html) { list.dataset.h = html; list.innerHTML = html; }
  }
  document.addEventListener("click", e => { if (e.target.closest?.("[data-z-pause]")) post("/pause").then(poll); });

  /* ---------- Stön från rätt håll, tätare ju fler de är. Hjärtslag när puben är nära att falla ---------- */
  function sound(m, t, now) {
    const walkers = Object.entries(m.board.fields).filter(([, z]) => z.kind !== "smitta");
    if (now > moanAt) {
      if (moanAt && walkers.length) {
        const [n, z] = walkers.sort((a, b) => left(a[1], t) - left(b[1], t))[Math.random() < .6 ? 0 : Math.random() * walkers.length | 0];
        Stage.play("z_moan", { gain: .28 + .5 * place(z, t), pan: .75 * Math.sin(ORDER.indexOf(+n) * 18 * Math.PI / 180), rate: { snabb: 1.2, stor: .85, jatte: .7 }[z.kind] ?? 1, vary: .08 });
      }
      moanAt = now + (2600 + Math.random() * 4200) / (1 + .12 * walkers.length);
    }
    const danger = m.board.limit - m.board.sick <= 3 || m.board.length - t < 20;
    if (danger && now > beatAt) { Sound.play("heartbeat"); beatAt = now + (m.board.limit - m.board.sick <= 1 ? 700 : 1050); }
  }

  /* Anropas från spel.js när ett fält smittas */
  function infected(e) {
    const a = ORDER.indexOf(+e.field) * 18 * Math.PI / 180;
    Stage.play("z_bite", { gain: .95, pan: .7 * Math.sin(a) });
    Sound.react(e.sick >= 7 ? "groan_big" : "groan", .25);
    const w = document.querySelector(".board-wrap");
    if (w && !still()) { w.classList.remove("z-shake"); void w.offsetWidth; w.classList.add("z-shake"); }
  }

  Stage.cues.zombie = (S, b, was, m) => {
    const effect = m.turn.at(-1)?.effect ?? "";
    if (/^Granat/.test(effect)) return S.play("bomb", { vary: 0 });
    if (effect === "Knuff!" || effect === "Alla backar!") return S.play("shoved");
    if (/kvar$/.test(effect)) { S.play("damage"); return S.play("z_die", { gain: .45, at: .08, rate: .9 }); }
    if (effect === "Fältet räddat!") { S.play("steal"); return S.play("shield_3", { at: .2, vary: 0 }); }
    if (effect) S.play("z_die", { at: .05, rate: effect === "Jätten är nere!" ? .7 : 1 });
    if (effect === "Jätten är nere!") S.play("collapse", { at: .35, vary: 0 });
  };

  function finish(m) {
    const b = m.board, won = b.over === "won";
    return { title: won ? "Solen går upp!" : "Puben föll", text: won ? `Ni höll ställningarna. ${plural(b.kills, "zombie", "zombier")} nere, som mest ${plural(b.worst, "smittat fält", "smittade fält")}.` : `${b.limit} fält smittades. Ni hann få ner ${plural(b.kills, "zombie", "zombier")}.`, colour: won ? "#a85400" : "#33520f", won };
  }

  Modes.add("zombie", {
    name: "Zombienatten",
    about: "Alla mot zombierna. De går mot puben även medan ni hämtar pilarna, så skynda er, men gå fram först när alla tre är kastade. Vid tio smittade fält faller puben.",
    view, board: () => "",
    headline: (m, i) => ({ big: String(m.board.players[i].kills), label: m.board.players[i].kills === 1 ? "zombie nere" : "zombier nere" }),
    facts: (m, i) => [`<b>${m.board.players[i].saves}</b> ${m.board.players[i].saves === 1 ? "fält räddat" : "fält räddade"}`],
    summary: m => [["Zombier", "Räddade fält", "Pilar"], i => [m.board.players[i].kills, m.board.players[i].saves, m.board.players[i].darts]],
    finish, infected,
  });
  requestAnimationFrame(frame);
})();
