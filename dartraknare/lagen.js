"use strict";
/* Vyer för spellägena. m = {mode, rules, current, players, board, turn, result, winner, aim} */
const Modes = (() => {
  const names = { cricket: "Cricket", clock: "Around the Clock", killer: "Killer" };
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const spare = ["#d93a0c", "#2433d6", "#b8106f", "#0a7547", "#6a22c4", "#04707c", "#a50f34", "#855400"];
  const col = i => typeof colour === "function" ? colour(i) : spare[i % spare.length];
  const short = t => t === "BULL" ? "Bull" : String(t);
  const numberName = n => n === 25 ? "Bull" : String(n);
  const closedCount = (b, i) => b.numbers.filter(n => (b.players[i].marks[n] ?? 0) >= 3).length;
  const lives = m => m.rules.lives ?? 3;

  /* Cricket: handritade streck, ett per märke */
  const strokes = ["M6.5 26.5Q14 19 25.5 5.5", "M7 6Q17 15.5 26 26", "M17 2.2C7 2 1.8 9 2.3 17S9 30 17 29.8 30 23.5 29.8 15.5 24 2 14.5 3"];
  const mark = (n, was) => `<svg class="lg-mark" viewBox="0 0 32 32" aria-label="${n} märken" role="img">${strokes.slice(0, n).map((d, i) => `<path d="${d}" pathLength="1"${i >= was ? ` class="lg-draw" style="animation-delay:${(i - was) * 90}ms"` : ""}/>`).join("")}</svg>`;

  function cricket(m, old) {
    const b = m.board, n = m.players.length, mid = n === 2;
    const aim = m.aim ? (m.aim === "BULL" ? 25 : +String(m.aim).replace(/^[SDT]/, "")) : null;
    const cols = mid ? "minmax(0,1fr) 19cqw minmax(0,1fr)" : `${n > 4 ? "11cqw" : "17cqw"} repeat(${n},minmax(0,1fr))`;
    const order = mid ? [0, -1, 1] : [-1, ...m.players.keys()];
    const at = c => c + 1;
    let h = "";
    order.forEach((i, c) => {
      const now = i === m.current ? " now" : "";
      h += i < 0 ? `<div class="lg-corner" style="grid-area:1/${at(c)}">${m.rules.cutthroat ? "Lägst vinner" : ""}</div>`
        : `<div class="lg-head${now}" style="grid-area:1/${at(c)}"><span>${esc(m.players[i].name)}</span><b class="${old && old.players[i].points !== b.players[i].points ? "lg-bump" : ""}">${b.players[i].points}</b></div>`;
      b.numbers.forEach((num, r) => {
        const shut = b.closed.includes(num) ? " shut" : "";
        if (i < 0) h += `<div class="lg-num${shut}${num === aim ? " aim" : ""}" style="grid-area:${r + 2}/${at(c)}">${numberName(num)}</div>`;
        else {
          const v = Math.min(3, b.players[i].marks[num] ?? 0);
          h += `<div class="lg-cell${now}${shut}" style="grid-area:${r + 2}/${at(c)}">${mark(v, old ? Math.min(3, old.players[i].marks[num] ?? 0) : v)}</div>`;
        }
      });
    });
    b.numbers.forEach((num, r) => {
      if (b.closed.includes(num)) h += `<i class="lg-strike${old && !old.closed.includes(num) ? " lg-wipe" : ""}" style="grid-area:${r + 2}/1/auto/-1"></i>`;
    });
    return `<div class="lg-cricket${n > 4 ? " tight" : ""}" style="grid-template-columns:${cols}">${h}</div>`;
  }

  /* Klockan: ormbana med 11 + 11 stopp */
  const stop = i => i < 11 ? [42 + i * 84, 36] : [42 + (21 - i) * 84, 180];
  function initials(players) {
    const first = players.map(p => [...p.name.trim()][0]?.toUpperCase() ?? "?");
    return players.map((p, i) => first.filter(f => f === first[i]).length < 2 ? first[i]
      : first[i] + ([...p.name.trim()].slice(1).find((ch, k) => players.every((q, j) => j === i || first[j] !== first[i] || [...q.name.trim()][k + 1] !== ch)) ?? i + 1));
  }
  function tokens(b) { // var varje spelares bricka ska sitta
    const seen = {};
    const where = b.players.map(p => Math.min(p.pos, b.targets.length - 1));
    return where.map((at, i) => {
      const k = seen[at] = (seen[at] ?? -1) + 1;
      const count = where.filter(w => w === at).length;
      const [x, y] = stop(at);
      const wide = Math.min(3, count - Math.floor(k / 3) * 3);
      return [x + (k % 3 - (wide - 1) / 2) * 27, y + 46 + Math.floor(k / 3) * 26];
    });
  }
  function clock(m, old) {
    const b = m.board, me = b.players[m.current], next = Math.min(me.pos, b.targets.length - 1);
    const line = to => {
      let d = `M${stop(0)}`;
      for (let i = 1; i <= to; i++) d += i === 11 ? `C966 36 966 180 ${stop(11)}` : `L${stop(i)}`;
      return d;
    };
    let h = `<path class="lg-road" d="${line(21)}"/>${next ? `<path class="lg-walked" d="${line(next)}"/>` : ""}`;
    b.targets.forEach((t, i) => {
      const [x, y] = stop(i), aim = i === next, label = short(t);
      h += `<g class="lg-stop${aim ? " aim" : i < me.pos ? " done" : ""}${aim && old && old.players[m.current].pos !== me.pos ? " lg-pop" : ""}" transform="translate(${x} ${y})"><circle r="${aim ? 33 : 27}"/><text style="font-size:${aim ? (label.length > 2 ? 30 : 42) : label.length > 2 ? 23 : 30}px">${label}</text></g>`;
    });
    const spots = tokens(b), was = old && tokens(old), mark = initials(m.players);
    const order = [...m.players.keys()].sort((a, c) => (a === m.current) - (c === m.current));
    for (const i of order) {
      const [x, y] = spots[i], extra = Math.min(b.players[i].pos, 21) === next ? 7 : 0;
      const moved = was && old.players[i].pos !== b.players[i].pos;
      h += `<g transform="translate(${x} ${y + extra})"><g class="lg-token${i === m.current ? " now" : ""}${moved ? " lg-move" : ""}" style="${moved ? `--dx:${was[i][0] - x}px;--dy:${was[i][1] - y}px` : ""}"><title>${esc(m.players[i].name)}</title><circle r="12.5" fill="${col(i)}"/><text${[...mark[i]].length > 1 ? ' class="two"' : ""}>${esc(mark[i])}</text></g></g>`;
    }
    return `<svg class="lg-clock" viewBox="0 0 940 294" role="img" aria-label="Banan från 1 till Bull">${h}</svg>`;
  }

  /* Killer: varje liv är ett glas på bardisken */
  const glass = "M3 3H21L18.6 30Q18.5 32 16.5 32H7.5Q5.5 32 5.400 30Z";
  const beer = `<path class="beer" d="M4.2 9H19.8L18 29.500H6Z"/><path class="foam" d="M3.4 10Q2 5.500 6.500 5.500Q8 1.500 12 3.500Q16 1 17.500 5Q22 5 20.600 10Q17 12 15 9.500Q12 12.500 9 9.800Q6 12 3.4 10Z"/>`;
  const glasses = (left, was, max) => `<div class="lg-lives" role="img" aria-label="${left} av ${max} liv">${Array.from({ length: max }, (_, i) =>
    `<svg viewBox="0 0 24 34"${i >= left && i < was ? ' class="lost"' : ""}><path class="glass${i < left ? " full" : ""}" d="${glass}"/>${i < left ? `<g${i >= was ? ' class="lg-fill"' : ""}>${beer}</g>` : i < was ? `<g class="lg-drop">${beer}</g>` : ""}</svg>`).join("")}</div>`;
  const dagger = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 3l-3 8-7 7-5-5 7-7zM4 14l6 6M7 17l-4 4"/></svg>`;

  const ring = m => m.rules.whole ? "S" : "D", want = (m, p) => m.rules.whole ? p.number : `D${p.number}`;
  function killer(m, old) {
    const b = m.board, n = m.players.length, max = lives(m);
    const cols = n > 4 ? Math.ceil(n / 2) : n;
    return `<div class="lg-killer" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${b.players.map((p, i) => {
      const was = old?.players[i];
      const target = !p.out && i !== m.current && m.aim === `${ring(m)}${p.number}`;
      const cls = [i === m.current && "now", p.killer && !p.out && "is-killer", p.out && "out", target && "target"].filter(Boolean).join(" ");
      const status = p.out ? "Utslagen" : p.killer ? `${dagger}Killer` : target ? `Sikta här: ${want(m, p)}` : `Behöver ${want(m, p)}`;
      return `<div class="lg-card ${cls}" style="--own:${col(i)}"><div class="lg-in"><span class="lg-who">${esc(m.players[i].name)}</span><b class="lg-nr" aria-label="Nummer ${p.number}">${p.number}</b>${glasses(p.lives, was ? was.lives : p.lives, max)}<span class="lg-status${was && p.killer && !was.killer ? " lg-pop" : ""}">${status}</span></div></div>`;
    }).join("")}</div>`;
  }

  const views = { cricket, clock, killer }, added = {};
  /* Partylägena lägger till sig själva härifrån */
  const extra = {};
  function add(id, mode) { added[id] = mode; for (const k of ["finish", "infected"]) if (mode[k]) extra[k] = mode[k]; names[id] = mode.name; views[id] = mode.view; }
  const order = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
  const rings = () => (typeof radii !== "undefined" && radii) || [6.9, 17.1, 97.5, 108.5, 160.3, 171.7];
  function sector(n, r0 = rings()[1], r1 = rings()[5]) {
    const a = (order.indexOf(+n) * 18 - 99) * Math.PI / 180, b = a + Math.PI / 10;
    const at = (v, q) => `${(q * Math.cos(v)).toFixed(2)} ${(q * Math.sin(v)).toFixed(2)}`;
    return `M${at(a, r0)}L${at(a, r1)}A${r1} ${r1} 0 0 1 ${at(b, r1)}L${at(b, r0)}A${r0} ${r0} 0 0 0 ${at(a, r0)}Z`;
  }
  function render(m, el) { // anropas ofta: rör inget om inget ändrats
    const who = JSON.stringify([m.mode, m.players.map(p => p.name)]);
    const key = JSON.stringify([who, m.rules, m.current, m.board, m.aim, document.body.dataset.theme]);
    const last = el.modes;
    if (last?.key === key && el.firstElementChild) return;
    el.modes = { key, who, board: m.board };
    const old = last?.who === who && el.firstElementChild ? last.board : null;
    el.innerHTML = `<div class="lg">${views[m.mode](m, old)}</div>`;
    const layer = document.getElementById("board-mode");
    if (layer) layer.innerHTML = added[m.mode]?.board?.(m, old) ?? "";
  }

  function headline(m, i = m.current) {
    if (added[m.mode]) return added[m.mode].headline(m, i);
    const p = m.board.players[i];
    if (m.mode === "cricket") return { big: String(p.points), label: "poäng" };
    if (m.mode === "clock") return p.pos >= m.board.targets.length ? { big: "Klar", label: "hela varvet" } : { big: short(m.board.targets[p.pos]), label: "nästa mål" };
    return { big: String(p.lives), label: p.out ? "utslagen" : p.killer ? "liv, killer" : `liv, behöver ${want(m, p)}` };
  }

  function facts(m, i) {
    if (added[m.mode]) return added[m.mode].facts(m, i);
    const p = m.board.players[i];
    if (m.mode === "cricket") return [`<b>${closedCount(m.board, i)}</b> av ${m.board.numbers.length} stängda`];
    if (m.mode === "clock") return [`<b>${p.pos}</b> av ${m.board.targets.length} klara`];
    return [`nummer <b>${p.number}</b>`, p.out ? "<b>utslagen</b>" : p.killer ? "<b>killer</b>" : ""];
  }
  const table = (m, colourOf = col) => m.players.map((q, i) =>
    `<li class="${i === m.current ? "now" : ""}${m.board.players?.[i]?.out ? " lg-gone" : ""}" style="--pc:${colourOf(i)}"><span class="who">${esc(q.name)}</span><span class="rest">${headline(m, i).big}</span><span class="facts">${facts(m, i).map(f => f && `<span>${f}</span>`).join("")}</span></li>`).join("");

  function summary(m) {
    const b = m.board, darts = i => b.players[i].darts ?? m.players[i].darts ?? "–";
    const [heads, cells] = added[m.mode] ? added[m.mode].summary(m) : m.mode === "cricket" ? [["Poäng", "Stängda", "Märken", "Pilar"], i => [b.players[i].points, closedCount(b, i), Object.values(b.players[i].marks).reduce((a, v) => a + v, 0), darts(i)]]
      : m.mode === "clock" ? [["Klara", "Träffar", "Pilar", "Träffprocent"], i => [b.players[i].pos, b.players[i].hits, darts(i), b.players[i].darts ? `${Math.round(100 * b.players[i].hits / b.players[i].darts)} %` : "–"]]
      : [["Nummer", "Liv kvar", "Killer", "Pilar"], i => [b.players[i].number, b.players[i].lives, b.players[i].killer ? "Ja" : "Nej", darts(i)]];
    return `<table><tr><th>Spelare</th>${heads.map(t => `<th>${t}</th>`).join("")}</tr>${m.players.map((p, i) =>
      `<tr><td>${esc(p.name)}${i === m.winner && m.mode !== "zombie" ? " (vinnare)" : ""}</td>${cells(i).map(v => `<td>${v}</td>`).join("")}</tr>`).join("")}</table>`;
  }

  return { finish: m => extra.finish(m), infected: e => extra.infected(e), names, render, headline, table, summary, add, about: id => added[id]?.about ?? "", esc, col, sector, radii: rings };
})();
