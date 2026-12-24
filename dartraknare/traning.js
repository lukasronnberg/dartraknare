"use strict";
/* Träningsläget: intro, kast, resultat, klart och startrutan. Tavlan är samma element som i matchen. */
const Training = (() => {
  const FOCUS = [["", "Coachen väljer"], ["precision", "Precision"], ["trippel", "Tripplar"], ["dubbel", "Dubblar"], ["bull", "Bull"], ["avslut", "Avslut"]];
  const TIP = { bra: "Bra jobbat", prova: "Prova i nästa runda", info: "Bra att veta" };
  const RINGS = [[10, 20, 30], [15, 30, 45], [20, 40, 60], [30, 60, 90], [40, 80, 120], [60, 120, 180]];

  document.body.insertAdjacentHTML("beforeend", `<main id="training" class="game training" hidden>
    <header><div class="t-me" id="t-me"></div><div class="t-plan" id="t-plan"></div>
      <nav><button type="button" class="quiet" data-open="camera">Kamera</button><button type="button" class="quiet" data-t="end">Avsluta träningen</button></nav></header>
    <section class="board-wrap t-left"><div id="t-board"></div><figure id="t-plot" hidden></figure></section>
    <section class="t-stage" id="t-stage"></section>
  </main>
  <dialog id="train-new" aria-labelledby="train-h">
    <h2 id="train-h">Träning</h2>
    <p>Coachen väljer övningar efter hur du kastar och ger tips mellan rundorna.</p>
    <form id="train-form">
      <fieldset><legend>Vem tränar?</legend><div class="row"><div class="seg" id="train-who"></div><input id="train-name" maxlength="16" placeholder="Nytt namn" aria-label="Nytt namn" autocomplete="off"></div></fieldset>
      <div id="train-info" aria-live="polite"></div>
      <fieldset id="train-focus-set"><legend>Vill du öva något särskilt?</legend><div class="seg" id="train-focus"></div></fieldset>
      <p id="train-error" role="alert"></p>
      <div class="row"><button class="next" id="train-go">Starta träningen</button><button type="button" class="quiet" data-close>Avbryt</button></div>
    </form>
  </dialog>`);

  const main = $("training"), stage = $("t-stage"), dialog = $("train-new");
  let now = null;        // senaste state.training
  let screen = "";       // vilken skärm som är byggd
  let reached = "";      // övning där målet redan har ljudat
  let tipKey = null, asked = 0, askTimer = 0, run = null;

  /* Skriv bara när något ändrats, och behåll fokus i det som byggs om. */
  function set(el, html) {
    if (!el || el._h === html) return false;
    const a = el.contains(document.activeElement) ? document.activeElement : null;
    const key = a && (a.dataset.id ? `[data-id="${CSS.escape(a.dataset.id)}"]` : a.dataset.t ? `[data-t="${a.dataset.t}"]` : null);
    el._h = html; el.innerHTML = html;
    if (a && el !== a) (key && el.querySelector(key) || el.querySelector("button:not(:disabled)"))?.focus({ preventScroll: true });
    return true;
  }
  const num = v => v === null || v === undefined || v === "" ? "–" : String(v);
  const pct = v => Math.max(0, Math.min(1, +v || 0));

  /* Krymp texten i en ruta tills den får plats. Under 1,3 u går den aldrig, då får rutan rulla. */
  function fit(root = main) {
    root.querySelectorAll("[data-fit]").forEach(el => {
      let k = 1;
      el.style.setProperty("--fit", k);
      while (k > .56 && el.scrollHeight > el.clientHeight + 2) el.style.setProperty("--fit", (k -= .04).toFixed(2));
    });
  }

  /* ---------- Nivåer och milstolpar ---------- */
  const need = l => l.need > 0 ? `${l.into} av ${l.need} XP till nivå ${l.level + 1}` : "Högsta nivån nådd";
  function levelCard(l) {
    if (!l) return "";
    const more = [l.next_title && l.next_title_level ? `${esc(l.next_title)} på nivå ${l.next_title_level}` : "", l.week ? `${l.week} XP den här veckan` : ""].filter(Boolean);
    return `<div class="lvl">
      <p class="lvl-n"><small>Nivå</small><span class="lvl-num"><b>${esc(l.level)}</b></span></p>
      <p class="lvl-title">${esc(l.title)}</p>
      <div class="lvl-bar" role="progressbar" aria-label="Mot nästa nivå" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(100 * (l.need > 0 ? pct(l.share) : 1))}"><i style="transform:scaleX(${l.need > 0 ? pct(l.share) : 1})"></i></div>
      <p class="lvl-need">${need(l)}</p>
      ${more.length ? `<p class="lvl-more">${more.join("<br>")}</p>` : ""}
    </div>`;
  }
  function badges(list) {
    if (!list?.length) return "";
    return `<ul class="badges">${list.map(b => `<li class="${b.done ? "done" : ""}"><b>${esc(b.title)}</b><span>${esc(b.text)}</span>${b.done
      ? `<small>${b.date ? "Klar " + esc(String(b.date).slice(0, 10)) : "Klar"}</small>`
      : `<i role="img" aria-label="${Math.round(100 * pct(b.share))} procent"><i style="transform:scaleX(${pct(b.share)})"></i></i>`}</li>`).join("")}</ul>`;
  }

  /* ---------- Gemensamt: huvud och plan ---------- */
  function head(t) {
    set($("t-me"), `<b>${esc(t.name)}</b>${t.level ? `<span>Nivå ${esc(t.level.level)}</span>` : ""}`);
    const word = { klar: "klar", nu: "pågår", kvar: "kvar", hoppad: "hoppad" };
    set($("t-plan"), t.plan?.length ? `<ol>${t.plan.map(p => `<li class="${esc(p.state)}${p.state === "klar" && p.passed === false ? " failed" : ""}" title="${esc(p.title)}"><span class="sr">${esc(p.title)}, ${word[p.state] ?? ""}${p.state === "klar" && p.passed === false ? ", inte klarad" : ""}</span></li>`).join("")}</ol>
      <p>${t.phase === "klart" ? (t.kind === "start" ? "Kalibreringen klar" : "Passet klart") : t.kind === "start" && t.steps < 2 ? "Kalibrering" : `Övning ${esc(t.step)} av ${esc(t.steps)}`}</p>` : "");
  }
  const eyebrow = b => [b.skill_name, b.stage ? `steg ${b.stage}` : ""].filter(Boolean).map(esc).join(", ");

  /* ---------- Intro ---------- */
  function buildIntro() {
    stage.innerHTML = `<div class="t-body t-intro" data-fit></div>
      <div class="t-actions"><button type="button" class="next t-big" data-t="go">Börja kasta</button><button type="button" class="quiet" data-t="skip">Hoppa över</button><p class="t-hint" role="status"></p></div>`;
  }
  function intro(t) {
    const b = t.block;
    set(stage.querySelector(".t-body"), `<p class="t-eyebrow">${eyebrow(b)}</p>
      <h1 class="t-title">${esc(b.title)}</h1>
      <p class="t-why">${esc(b.why)}</p>
      <ol class="t-how">${(b.how ?? []).map(h => `<li>${esc(h)}</li>`).join("")}</ol>
      <div class="t-goal"><small>Målet</small><p>${esc(b.goal_text)}</p></div>`);
    set(stage.querySelector(".t-hint"), offline ? "Ingen kontakt med programmet." : esc(cameraHint(t)));
  }

  /* ---------- Kast ---------- */
  function buildCast() {
    tipKey = null;
    stage.innerHTML = `<div class="t-top">
        <div class="t-aim" data-fit></div>
        <div class="t-score"></div>
      </div>
      <div class="t-track"><div class="t-meter"><i></i></div><p></p></div>
      <div class="t-tip" role="status" aria-live="polite"></div>
      <div class="t-darts"></div>
      <div class="t-actions"><p class="t-hint" role="status"></p><span class="row t-buttons"></span></div>`;
  }
  const cameraHint = t => {
    const cam = state.camera;
    if (!cam.live) return t.phase === "kast" ? "Klicka på tavlan där pilen sitter." : "Ingen kamera. Du klickar in pilarna på tavlan.";
    if (!cam.ready) return "Töm tavlan så att kameran kan kalibreras.";
    return t.phase === "kast" && (t.block.turn.length >= 3 || t.block.closed && t.block.turn.length) ? "Plocka ut pilarna och fortsätt." : "";
  };
  function showTip(b) {
    const tip = b.tip, box = stage.querySelector(".t-tip");
    const key = JSON.stringify(tip ?? ["", b.how?.[0]]);
    if (key === tipKey) return;
    const first = tipKey === null;
    tipKey = key;
    const el = document.createElement("div");
    el.className = tip ? `t-say ${["bra", "prova", "info"].includes(tip.kind) ? tip.kind : "info"}` : "t-say idle";
    el.dataset.fit = "";
    el.innerHTML = tip ? `<small>${TIP[tip.kind] ?? TIP.info}</small><h2>${esc(tip.title)}</h2><p>${esc(tip.text)}</p>`
      : `<small>Tänk på</small><p>${esc(b.how?.[0] ?? "Kasta i din vanliga takt.")}</p>`;
    const old = [...box.children];
    box.append(el);
    fit(box);
    if (first || calm.matches) { old.forEach(o => o.remove()); return; }
    /* Bara toning: inget som rör sig medan man siktar. Först ut, sedan in. */
    old.forEach(o => { o.setAttribute("aria-hidden", "true"); o.animate([{ opacity: getComputedStyle(o).opacity }, { opacity: 0 }], { duration: 300, easing: "ease-out", fill: "forwards" }).finished.then(() => o.remove(), () => {}); });
    el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 600, delay: 250, easing: "ease-out", fill: "backwards" });
  }
  function cast(t) {
    const b = t.block, q = sel => stage.querySelector(sel);
    const hasGoal = b.goal !== null && b.goal !== undefined, done = hasGoal && b.score >= b.goal;
    let changed = set(q(".t-aim"), `<p>${b.left === null || b.left === undefined ? "Sikta på" : `<b>${esc(b.left)}</b> kvar, sikta på`}</p><h1>${esc(b.aim_text)}</h1>`);
    set(q(".t-score"), hasGoal ? `<p>${done ? "Målet klarat" : esc(b.unit || "Mot målet")}</p><p class="t-num ${done ? "done" : ""}"><b>${esc(b.score)}</b><span>av ${esc(b.goal)}</span></p>`
      : `<p>Pilar</p><p class="t-num"><b>${esc(b.n)}</b><span>av ${esc(b.count)}</span></p>`);
    q(".t-meter i").style.transform = `scaleX(${pct(hasGoal ? b.score / (b.goal || 1) : b.n / (b.count || 1))})`;
    set(q(".t-track p"), [hasGoal ? `Pil ${Math.min(b.n + 1, b.count)} av ${esc(b.count)}` : "Inget mål, kasta som vanligt",
      b.best === null || b.best === undefined ? "" : `Ditt bästa: ${esc(b.best)}`].filter(Boolean).map(s => `<span>${s}</span>`).join(""));
    showTip(b);
    const turn = b.turn ?? [], slots = Math.max(turn.length, Math.min(3, turn.length + (b.rest ?? 3 - turn.length)));
    changed = set(q(".t-darts"), [0, 1, 2].map(i => {
      const x = turn[i];
      if (!x) return `<div class="dart${i < slots ? "" : " none"}"><small>${i < slots ? `Pil ${i + 1}` : ""}</small></div>`;
      const text = x.text || (x.hit ? "träff" : "");
      return `<button type="button" class="dart hit ${x.hit ? "good" : ""} ${picked === x.id ? "sel" : ""}" data-id="${esc(x.id)}" aria-label="Pil ${i + 1}: ${esc(label(x.field))}${text ? ", " + esc(text) : ""}. Rätta."><b>${esc(short(x.field))}</b><small>${esc(text)}</small></button>`;
    }).join("")) || changed;
    const at = turn.findIndex(d => d.id === picked);
    set(q(".t-hint"), offline ? "Ingen kontakt med programmet. Starta spelet igen i Terminal." : picked ? `Klicka på fältet där pil ${at + 1} sitter.` : esc(cameraHint(t)));
    set(q(".t-buttons"), picked ? `<button type="button" class="quiet" data-t="miss">Miss</button><button type="button" class="quiet" data-t="remove">Ta bort pilen</button><button type="button" class="quiet" data-t="cancel">Avbryt</button>`
      : `<button type="button" class="quiet" data-t="undo" ${b.n ? "" : "disabled"}>Ångra</button><button type="button" class="quiet" data-t="skip">Hoppa över</button>`);
    if (changed) fit(stage.querySelector(".t-top"));
  }

  /* ---------- Resultat ---------- */
  function factsTable(facts) {
    if (!facts?.length) return "";
    const before = facts.some(f => f[2] !== null && f[2] !== undefined);
    return `<table class="t-facts"><tr><th></th><th scope="col">Nu</th>${before ? `<th scope="col">Förra gången</th>` : ""}</tr>${facts.map(([a, v, p]) => `<tr><th scope="row">${esc(a)}</th><td>${esc(num(v))}</td>${before ? `<td class="old">${esc(num(p))}</td>` : ""}</tr>`).join("")}</table>`;
  }
  /* Träffbilden: siktet i mitten, ringar med mått i mm. y växer nedåt, som på tavlan. */
  function plot(points) {
    const d = points.map(p => Math.hypot(...p)).sort((a, b) => a - b), most = d[Math.floor((d.length - 1) * .9)];
    const rings = RINGS.find(r => r[2] >= most * 1.05) ?? RINGS.at(-1), max = rings[2], R = 100, s = R / max;
    const mean = [0, 1].map(k => points.reduce((a, p) => a + p[k], 0) / points.length);
    const at = p => { const r = Math.hypot(...p) * s, k = r > R + 7 ? (R + 7) / r : 1; return [p[0] * s * k, p[1] * s * k, k < 1]; };
    const [mx, my] = at(mean);
    return `<svg viewBox="-122 -122 244 244" role="img" aria-label="${points.length} pilar runt siktet. Ringarna ligger ${rings.join(", ")} millimeter från siktet.">
      ${rings.map(r => `<circle class="ring-mm" r="${r * s}"/>`).join("")}
      <path class="axis" d="M-108 0H108M0-108V108"/>
      ${points.map(p => { const [x, y, out] = at(p); return `<circle class="shot${out ? " out" : ""}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4"/>`; }).join("")}
      <circle class="aim-dot" r="3"/>
      ${points.length >= 4 ? `<circle class="mean" cx="${mx.toFixed(1)}" cy="${my.toFixed(1)}" r="8"/>` : ""}
      ${rings.map(r => `<text x="${(r * s * .707).toFixed(1)}" y="${(-r * s * .707 - 2).toFixed(1)}">${r} mm</text>`).join("")}
    </svg><figcaption><span><i class="k-aim"></i>Siktet</span><span><i class="k-shot"></i>Dina pilar</span>${points.length >= 4 ? `<span><i class="k-mean"></i>Mitten av dem</span>` : ""}</figcaption>`;
  }
  function buildResult() {
    stage.innerHTML = `<div class="t-body t-result" data-fit></div>
      <div class="t-actions"><button type="button" class="next t-big" data-t="go"></button><button type="button" class="quiet" data-t="undo">Ångra sista pilen</button><p class="t-hint" role="status"></p></div>`;
  }
  function result(t) {
    const b = t.block, r = b.result ?? { headline: "", facts: [], points: [] };
    const from = r.stage_from, to = r.stage_to;
    const step = from && to && from !== to ? `<p class="t-step ${to > from ? "up" : ""}">${to > from ? "Upp till" : "Tillbaka till"} steg <b>${esc(to)}</b> <small>från steg ${esc(from)}</small></p>` : r.again ? `<p class="t-step"><small>Klara målet en gång till, så går du upp till steg ${esc(to + 1)}.</small></p>` : "";
    set(stage.querySelector(".t-body"), `<p class="t-eyebrow">${esc(b.title)}</p>
      <h1 class="t-title ${r.passed ? "passed" : ""}">${esc(r.headline)}</h1>${step}
      ${factsTable(r.facts)}
      ${r.tip ? `<div class="t-say ${["bra", "prova", "info"].includes(r.tip.kind) ? r.tip.kind : "info"}"><small>${TIP[r.tip.kind] ?? TIP.info}</small><h2>${esc(r.tip.title)}</h2><p>${esc(r.tip.text)}</p></div>` : ""}`);
    const go = stage.querySelector('[data-t="go"]'), word = t.step >= t.steps ? "Visa sammanfattningen" : "Nästa övning";
    if (go.textContent !== word) go.textContent = word;
    set(stage.querySelector(".t-hint"), offline ? "Ingen kontakt med programmet." : state.camera.live && b.turn?.length ? "Plocka ut pilarna." : "");
    const fig = $("t-plot");
    if (r.points?.length) set(fig, `<h2>Så här satt pilarna</h2>${plot(r.points)}`);
  }

  /* ---------- Klart ---------- */
  function buildDone(t) {
    run = null;
    stage.innerHTML = `<div class="t-sum">
        <div class="t-body" data-fit></div>
        <div class="t-actions"><button type="button" class="next t-big" data-t="done">Klar</button><button type="button" class="quiet" data-t="again">Ett pass till</button><p class="t-hint" role="status"></p></div>
      </div>
      <div class="t-prog" data-fit><div class="t-xp"></div><div class="t-skills"></div></div>`;
  }
  function skillRows(list) {
    return list?.length ? `<h2>Dina färdigheter</h2><ul>${list.map(s => {
      const from = s.from, up = s.stage && from && s.stage > from, down = s.stage && from && s.stage < from;
      return `<li><span class="sk-name">${esc(s.name)}</span><span class="sk-bar" aria-hidden="true">${Array.from({ length: 10 }, (_, i) => `<i class="${i < (s.stage ?? 0) ? (up && i >= from ? "new" : "on") : ""}"></i>`).join("")}</span><span class="sk-step ${up ? "up" : ""}">${s.stage ? (up || down ? `steg ${esc(from)} till ${esc(s.stage)}` : `steg ${esc(s.stage)}`) : "inte mätt"}</span></li>`;
    }).join("")}</ul>` : "";
  }
  function done(t) {
    const s = t.summary ?? { headline: "Passet är klart", text: "", facts: [], skills: [] };
    const body = set(stage.querySelector(".t-sum .t-body"), `<h1 class="t-title">${esc(s.headline)}</h1>
      <p class="t-coach">${esc(s.text)}</p>
      ${factsTable(s.facts)}
      ${s.next ? `<div class="t-next"><small>Nästa gång</small><h2>${esc(s.next.title)}</h2><p>${esc(s.next.text)}</p></div>` : ""}`);
    const skills = set(stage.querySelector(".t-skills"), skillRows(s.skills));
    set(stage.querySelector(".t-hint"), offline ? "Ingen kontakt med programmet." : "");
    const xp = xpBlock(t.xp, t.level);
    if (body || skills || xp) fit(stage);
  }
  /* XP-rutan byggs en gång. Stapeln går sedan från nivån före till nivån efter. */
  function xpBlock(x, level) {
    const box = stage.querySelector(".t-xp");
    const key = JSON.stringify(x ? [x.total, x.parts, x.counts, x.why, x.from?.level, x.from?.share, x.to?.level, x.to?.share] : ["inget", level?.level, level?.share]);
    if (box._k === key) return false;
    box._k = key; run = null;
    const counts = x?.counts && x.from && x.to && x.total > 0;
    const end = x?.to ?? level;
    box.innerHTML = !end ? "" : `<div class="t-gained">${x ? (x.counts ? `<p class="t-gain"><b>+${esc(x.total)}</b> XP</p>` : `<p class="t-why-not">${esc(x.why || "Det här passet gav ingen XP.")}</p>`) : ""}<p class="t-up" role="status"></p></div>
      <div class="t-card">${levelCard(counts ? x.from : end)}</div>
      ${x?.counts && x.parts?.length ? `<ul class="t-parts">${x.parts.map(p => `<li><span>${esc(p.text)}</span><b>+${esc(p.xp)}</b></li>`).join("")}</ul>` : ""}`;
    if (counts) fill(box, x.from, x.to);
    return true;
  }
  const share = l => l.need > 0 ? pct(l.share) : 1;
  function showLevel(box, l) {
    box.querySelector(".lvl-title").textContent = l.title;
    box.querySelector(".lvl-need").textContent = need(l);
    const more = box.querySelector(".lvl-more");
    if (more) more.innerHTML = [l.next_title && l.next_title_level ? `${esc(l.next_title)} på nivå ${l.next_title_level}` : "", l.week ? `${l.week} XP den här veckan` : ""].filter(Boolean).join("<br>");
    box.querySelector(".lvl-bar").setAttribute("aria-valuenow", Math.round(100 * share(l)));
  }
  async function fill(box, from, to) {
    const bar = box.querySelector(".lvl-bar i"), me = run = { fast: false, anim: null };
    const final = () => {
      bar.style.transform = `scaleX(${share(to)})`;
      box.querySelector(".lvl-num").innerHTML = `<b>${esc(to.level)}</b>`;
      showLevel(box, to);
      if (to.level > from.level) box.querySelector(".t-up").textContent = to.title !== from.title ? `Ny nivå och ny titel: ${to.title}` : "Ny nivå";
      fit(stage);
    };
    if (calm.matches) return final();
    const move = async (el, frames, ms, delay = 0, easing = "cubic-bezier(.45, 0, .2, 1)") => {
      me.anim = el.animate(frames, { duration: ms, delay, easing, fill: "both" });
      if (me.fast) me.anim.playbackRate = 8;
      await me.anim.finished;
    };
    let at = share(from);
    bar.style.transform = `scaleX(${at})`;
    try {
      for (let l = from.level; l <= to.level; l++) {
        const goal = l === to.level ? share(to) : 1;
        await move(bar, [{ transform: `scaleX(${at})` }, { transform: `scaleX(${goal})` }], 500 + 900 * Math.abs(goal - at), l === from.level ? 500 : 80);
        if (run !== me || !bar.isConnected) return;
        bar.style.transform = `scaleX(${goal})`; me.anim.cancel(); at = goal;
        if (l === to.level) break;
        /* Nivåbytet: siffran byts, stapeln tonar ut och börjar om från noll. */
        const slot = box.querySelector(".lvl-num");
        const old = slot.firstElementChild, next = document.createElement("b");
        next.textContent = l + 1;
        slot.append(next);
        Stage.play("tr_level");
        box.querySelector(".t-up").textContent = "Ny nivå";
        box.querySelector(".t-up").animate([{ opacity: 0, transform: "translateY(.4em)" }, { opacity: 1, transform: "none" }], { duration: 400, easing: "cubic-bezier(.16, 1, .3, 1)" });
        old.animate([{ transform: "none", opacity: 1 }, { transform: "translateY(-100%)", opacity: 0 }], { duration: me.fast ? 60 : 500, easing: "cubic-bezier(.16, 1, .3, 1)", fill: "forwards" }).finished.then(() => old.remove(), () => {});
        next.animate([{ transform: "translateY(100%)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: me.fast ? 60 : 500, easing: "cubic-bezier(.16, 1, .3, 1)" });
        await move(bar, [{ opacity: 1 }, { opacity: 0 }], 250, 500, "ease-out");
        if (run !== me || !bar.isConnected) return;
        bar.style.transform = "scaleX(0)"; me.anim.cancel(); at = 0;
      }
      final();
    } catch {} // avbruten av en ombyggnad
  }

  /* ---------- Rita ---------- */
  const BUILD = { intro: buildIntro, kast: buildCast, resultat: buildResult, klart: buildDone };
  const DRAW = { intro, kast: cast, resultat: result, klart: done };

  function render(t) {
    now = t;
    const b = t.block, phase = DRAW[t.phase] ? t.phase : "intro";
    const key = JSON.stringify([phase, t.name, t.kind, t.step, b?.exercise]);
    const fresh = key !== screen;
    if (fresh) {
      const inside = main.contains(document.activeElement) || document.activeElement === document.body;
      screen = key;
      main.dataset.phase = phase;
      $("t-plot").replaceChildren(); $("t-plot")._h = null;
      stage._h = null;
      BUILD[phase](t);
      stage.scrollTop = 0;
      if (inside && phase !== "kast" && !document.querySelector("dialog[open]")) stage.querySelector('[data-t="go"], [data-t="done"]').focus({ preventScroll: true });
    }
    const points = phase === "resultat" && b?.result?.points?.length > 0;
    $("t-plot").hidden = !points;
    main.classList.toggle("plot", !!points);
    const turn = phase === "kast" ? b.turn ?? [] : [];
    if (picked && !turn.some(d => d.id === picked)) picked = null;
    Flight.sync(turn, 0);
    drawPins(turn);
    drawAim(phase === "klart" ? null : b?.aim);
    head(t);
    if (phase === "klart" || b) DRAW[phase](t);
    if (fresh) fit();
  }

  function place(on) {
    main.hidden = !on;
    const home = on ? $("t-board") : $("board").parentNode === $("t-board") ? document.querySelector("#game .board-wrap") : null;
    if (home && $("board").parentNode !== home) { home.append($("board"), $("flight")); Flight.clear(); }
    if (!on) { screen = ""; now = null; run = null; reached = ""; }
  }

  function react(e) {
    if (e.kind === "train-phase") { picked = null; if (e.phase === "intro") reached = ""; return; }
    const f = e.field, late = flown.size && !calm.matches ? Flight.SNAP / 1000 - .02 : 0;
    Stage.dart(f, late);
    const block = `${now?.step}/${now?.block?.exercise}`, at = late + .3;
    if (e.done) { if (e.passed !== null && e.passed !== undefined) Stage.play(e.passed ? "tr_pass" : "tr_retry", { at }); }
    else if (e.passed && reached !== block) { reached = block; Stage.play("tr_goal", { at }); }
    else if (e.hit) Stage.play("tr_hit", { at: late + .1 });
    if (f !== "MISS") document.querySelectorAll(`#board [data-f="${CSS.escape(f)}"]`).forEach(p => { p.classList.remove("hot"); void p.getBoundingClientRect(); p.classList.add("hot"); });
  }

  /* ---------- Knappar och tangenter ---------- */
  const go = () => { if (now && (now.phase === "intro" || now.phase === "resultat")) post("/train-go").then(poll); };
  const redraw = () => { if (state?.training) render(state.training); };
  async function act(what) {
    if (what === "go") return go();
    if (what === "skip") return post("/train-skip").then(poll);
    if (what === "undo") return undo();
    if (what === "miss") return choose("MISS");
    if (what === "remove") return choose("FALSE");
    if (what === "cancel") { picked = null; return redraw(); }
    if (what === "end" || what === "done") return post("/train-end").then(poll);
    if (what === "again") { const name = now.name; await post("/train-end"); await post("/train", { name, focus: null }); return poll(); }
  }
  main.addEventListener("click", e => {
    if (run && !run.fast && e.target.closest(".t-prog")) { run.fast = true; if (run.anim) run.anim.playbackRate = 8; }
    const button = e.target.closest("button");
    if (!button) return;
    if (button.dataset.t) act(button.dataset.t);
    else if (button.dataset.id) { picked = picked === button.dataset.id ? null : button.dataset.id; redraw(); }
  });
  function key(e) {
    if (document.querySelector("dialog[open]") || e.metaKey || e.ctrlKey || e.altKey || !now) return;
    const turn = now.phase === "kast" ? now.block.turn ?? [] : [];
    if ((e.key === " " || e.key === "Enter") && !e.target.closest?.("button")) { e.preventDefault(); if (!e.repeat && (now.phase === "intro" || now.phase === "resultat")) { Stage.ui("go"); go(); } }
    else if (e.key === "Backspace" && (now.phase === "kast" || now.phase === "resultat")) { e.preventDefault(); Stage.ui("tap"); undo(); }
    else if ("123".includes(e.key) && turn[e.key - 1]) { picked = turn[e.key - 1].id; redraw(); }
    else if (e.key === "Escape") { picked = null; redraw(); }
  }
  addEventListener("resize", () => { if (!main.hidden) fit(); });

  /* ---------- Startrutan ---------- */
  const seg = (group, items, value) => items.map(([v, t]) => `<label><input type="radio" name="${group}" value="${esc(v)}" ${v === value ? "checked" : ""}><span>${esc(t)}</span></label>`).join("");
  const who = () => $("train-name").value.trim() || $("train-who").querySelector(":checked")?.value || "";
  const day = d => { const x = new Date(d); return isNaN(x) ? "" : x.toLocaleDateString("sv-SE", { day: "numeric", month: "long" }); };
  async function info() {
    const name = who(), mine = ++asked, box = $("train-info");
    let data = null;
    if (name) try {
      const r = await fetch(`/training-info?name=${encodeURIComponent(name)}`);
      data = r.ok ? await r.json() : null;
    } catch {}
    if (mine !== asked) return;
    const start = data?.kind === "start";
    $("train-focus-set").hidden = start;
    box.innerHTML = !data ? "" : `${levelCard(data.level)}<p class="train-kind"><b>${start ? "Först kalibreringskast" : "Ett träningspass"}</b>${start
      ? "30 pilar som du kastar som vanligt. Då vet coachen var du står."
      : `Ungefär 45 till 60 pilar.${data.last && day(data.last) ? ` Senast tränade du ${esc(day(data.last))}.` : ""}`}</p>`;
    $("train-go").textContent = start ? "Börja med kalibreringen" : "Starta träningen";
  }
  async function open() {
    if (!dialog.open) dialog.showModal();
    await Profile.load();
    const known = Profile.list.map(p => [p.name, p.name]);
    $("train-who").innerHTML = seg("t-who", known, known.some(k => k[0] === Profile.name) ? Profile.name : known[0]?.[0]);
    $("train-who").hidden = !known.length;
    $("train-focus").innerHTML = seg("t-focus", FOCUS, "");
    $("train-name").value = ""; $("train-error").textContent = "";
    info();
  }
  $("train-who").addEventListener("change", () => { $("train-name").value = ""; info(); });
  $("train-name").addEventListener("input", () => {
    const typed = !!$("train-name").value.trim();
    $("train-who").querySelectorAll("input").forEach((i, n) => { if (typed) i.checked = false; else if (!n) i.checked = true; });
    clearTimeout(askTimer); askTimer = setTimeout(info, 250);
  });
  dialog.addEventListener("click", e => { if (e.target === dialog) dialog.close(); });
  $("train-form").onsubmit = async e => {
    e.preventDefault();
    const name = who(), focus = $("train-focus-set").hidden ? "" : $("train-focus").querySelector(":checked")?.value;
    if (!name) { $("train-error").textContent = "Skriv ett namn först."; $("train-name").focus(); return; }
    await Sound.init();
    if (!await post("/train", { name, focus: focus || null })) { $("train-error").textContent = "Träningen gick inte att starta. Avsluta matchen eller övningen först."; return; }
    Profile.name = name;
    dialog.close();
    poll();
  };

  return { open, place, render, react, key, levelCard, badges };
})();
