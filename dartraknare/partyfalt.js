"use strict";
/* Partylägena Erövra och Tre i rad: panelen bredvid tavlan och det som målas på själva tavlan. */
(() => {
  const esc = Modes.esc, col = i => Modes.col(i);
  const ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
  const pt = (r, deg) => { const a = deg * Math.PI / 180; return `${(r * Math.sin(a)).toFixed(2)} ${(-r * Math.cos(a)).toFixed(2)}`; };
  const xy = (r, deg) => { const [x, y] = pt(r, deg).split(" "); return `x="${x}" y="${y}"`; };
  const arc = (r, from, to) => `M${pt(r, from)}A${r} ${r} 0 0 1 ${pt(r, to)}`;

  function initials(players) { // en eller två bokstäver som skiljer spelarna åt
    const names = players.map(p => [...p.name.trim()]);
    const first = names.map(n => n[0]?.toUpperCase() ?? "?");
    return names.map((n, i) => first.filter(f => f === first[i]).length < 2 ? first[i]
      : first[i] + (n.slice(1).find((ch, k) => names.every((q, j) => j === i || first[j] !== first[i] || q[k + 1] !== ch)) ?? i + 1));
  }
  const shieldIcon = `<svg class="pf-ico" viewBox="0 0 24 26" aria-hidden="true"><path d="M12 1l10 3.500v8c0 6.500-4 10.500-10 12.500C6 23 2 19 2 12.500v-8z"/></svg>`;

  /* ---------- Erövra: tavlan ---------- */
  function conquest(m, old) {
    const b = m.board, mark = initials(m.players);
    const [, outer, t0, t1, d0, d1] = Modes.radii();
    const bomb = old && b.last?.some(l => l.kind === "bomb") && ORDER.some(n => (old.shield[n] ?? 0) > (b.shield[n] ?? 0));
    let fills = "", walls = "", edges = "", labels = "", effects = "";
    ORDER.forEach((n, i) => {
      const who = b.owner[n];
      if (who === null || who === undefined) return;
      const sh = b.shield[n] ?? 1, was = old ? old.owner[n] ?? null : who, wsh = old ? old.shield[n] ?? 0 : sh;
      const kind = !old ? "" : was === null ? "claim" : was !== who ? "steal" : sh > wsh ? "defend" : sh < wsh ? "damage" : "";
      const mid = i * 18, c = col(who), taken = kind === "claim" || kind === "steal";
      const late = kind === "steal" ? " pf-late" : "", hit = kind === "damage" ? ` class="pf-shake${bomb ? " pf-after" : ""}"` : "";
      const whole = Modes.sector(n, outer, d1);

      let f = "";
      if (kind === "steal") f += `<path d="${whole}" fill="${col(was)}"/>`;
      f += `<path class="pf-fill${taken ? " pf-sweep" + late : ""}" d="${whole}" fill="${c}"/>`;
      f += `<g class="${taken ? "pf-appear" + late : ""}"><path class="pf-band" d="${Modes.sector(n, t0, t1)}"/><path class="pf-band" d="${Modes.sector(n, d0, d1)}"/></g>`;
      fills += `<g${hit}>${f}</g>`;

      /* sköldarna är murar: en, två eller tre */
      let w = "";
      for (let k = 0; k < sh; k++) {
        const fresh = old && !taken && k >= wsh;
        w += `<path class="pf-wall${fresh ? " pf-build" : ""}" d="${arc(86 - k * 16, mid - 6.6, mid + 6.6)}"/>`;
      }
      const top = 174 + sh * 2.6;
      w += `<path class="pf-battle${kind === "defend" ? " pf-thicken" : ""}" d="${arc((172.5 + top) / 2, mid - 9, mid + 9)}" style="stroke:${c};stroke-width:${(top - 172.5).toFixed(1)}"/>`;
      walls += `<g${hit}><g class="${taken ? "pf-appear" + late : ""}">${w}</g></g>`;
      if (kind === "damage") effects += `<path class="pf-flash pf-hurt${bomb ? " pf-after" : ""}" d="${whole}"/>`;
      if (kind === "damage") for (let k = sh; k < wsh; k++)
        effects += `<path class="pf-lost${bomb ? " pf-after" : ""}" d="${arc(86 - k * 16, mid - 6.6, mid + 6.6)}"/>`;

      /* gränsen runt ett sammanhängande område */
      const left = b.owner[ORDER[(i + 19) % 20]] === who, right = b.owner[ORDER[(i + 1) % 20]] === who;
      let e = `<path class="pf-edge" d="${arc(d1 - 1.8, mid - 9, mid + 9)}${arc(outer + 1.8, mid - 9, mid + 9)}"/>`;
      if (!left) e += `<path class="pf-edge" d="M${pt(outer, mid - 8.4)}L${pt(d1 - 1, mid - 8.6)}"/>`;
      e += right ? `<path class="pf-seam" d="M${pt(outer, mid + 9)}L${pt(d1, mid + 9)}"/>` : `<path class="pf-edge" d="M${pt(outer, mid + 8.4)}L${pt(d1 - 1, mid + 8.6)}"/>`;
      edges += `<g class="${taken ? "pf-appear" + late : ""}">${e}</g>`;

      const two = [...mark[who]].length > 1 ? " two" : "";
      labels += `<g class="${taken ? "pf-appear" + late : ""}"><circle class="pf-badge" cx="${pt(134.5, mid).split(" ")[0]}" cy="${pt(134.5, mid).split(" ")[1]}" r="16"/><text class="pf-init${two}" ${xy(134.5, mid)}>${esc(mark[who])}</text>`
        + `<circle class="pf-chip" cx="${pt(198, mid).split(" ")[0]}" cy="${pt(198, mid).split(" ")[1]}" r="17" fill="${c}"/><text class="pf-num" ${xy(198, mid)}>${n}</text></g>`;

      if (kind === "steal") {
        const crack = [20, 45, 68, 92, 118, 142, 170].map((r, k) => pt(r, mid + (k === 0 || k === 6 ? 0 : k % 2 ? 4.5 : -4.5))).join("L");
        effects += `<path class="pf-flash" d="${whole}"/><path class="pf-crack" pathLength="1" d="M${crack}"/>`;
      }
      if (kind === "claim") effects += `<path class="pf-flash pf-end" d="${whole}"/>`;
      if (taken) effects += `<path class="pf-lead${late}" d="${arc(d1, mid - 9, mid + 9)}"/>`;
      if (kind === "defend") effects += `<path class="pf-flash pf-soft" d="${whole}"/>`;
    });
    if (bomb) effects += `<circle class="pf-wave" r="190"/><circle class="pf-wave pf-second" r="190"/>`;
    return `<g class="pf-on">${fills}${walls}${edges}${labels}${effects}</g>`;
  }

  /* ---------- Erövra: panelen ---------- */
  function conquestView(m, old) {
    const b = m.board, n = m.players.length, mark = initials(m.players);
    const cells = [];
    b.players.forEach((p, i) => {
      for (let k = 0; k < p.fields; k++) cells.push(`<i class="${old && k >= old.players[i].fields ? "pf-pop" : ""}" style="--own:${col(i)}">${esc(mark[i])}</i>`);
    });
    while (cells.length < 20) cells.push("<i class=free></i>");
    const cols = n > 4 ? Math.ceil(n / 2) : n;
    const cards = b.players.map((p, i) => {
      const was = old?.players[i];
      return `<div class="pf-card${i === m.current ? " now" : ""}" style="--own:${col(i)}"><div class="pf-in">
        <span class="pf-who"><em>${esc(mark[i])}</em><span>${esc(m.players[i].name)}</span></span>
        <b class="pf-big${was && was.fields !== p.fields ? " pf-bump" : ""}">${p.fields}</b><small>fält</small>
        <span class="pf-shields${was && was.shields !== p.shields ? " pf-bump" : ""}" aria-label="${p.shields} sköldar">${shieldIcon}${p.shields}</span></div></div>`;
    }).join("");
    return `<div class="pf-erovra">
      <div class="pf-top"><strong>${b.extra ? "Extrarunda" : `Runda ${b.round} av ${b.rounds}`}</strong><span>11 fält vinner direkt</span></div>
      <div class="pf-bar" role="img" aria-label="Vem som äger de 20 fälten">${cells.join("")}</div>
      <div class="pf-cards${n > 4 ? " many" : ""}${n > 6 ? " full" : ""}" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${cards}</div></div>`;
  }

  /* ---------- Tre i rad ---------- */
  const TEAM = ["kryss", "ring"];
  const teamOf = (b, i) => { const t = b.teams.findIndex(x => x.includes(i)); return t < 0 ? i % 2 : t; };
  const teamCol = (b, t) => col(b.teams[t]?.[0] ?? t);
  const label = t => String(t) === "BULL" || +t === 25 ? "Bull" : String(t);
  const isBull = t => label(t) === "Bull";
  const owned = (b, t) => b.cells.filter(c => c.team === t).length;
  /* kryss och ring i en ruta 100 x 100 kring origo, ritade som streck */
  const symbol = (team, draw, cls = "") => `<g class="pf-sym${draw ? " pf-draw" : ""} ${cls}">${(team === 0 ? ["M-32 -32L32 32", "M32 -32L-32 32"] : ["M0 -36C20 -36 36 -20 36 0S20 36 0 36S-36 20 -36 0S-20 -36 0 -36Z"])
    .map(d => `<path pathLength="1" d="${d}"/>`).join("")}</g>`;
  const fresh = (old, b, k) => !!old && b.cells[k].team !== null && (old.cells[k].team !== b.cells[k].team);

  function noughts(m, old) {
    const b = m.board, [, outer, , , , d1] = Modes.radii();
    const cell = new Map(b.cells.map((c, k) => [isBull(c.target) ? 25 : +c.target, k]));
    let h = "", top = "";
    ORDER.forEach((n, i) => {
      const k = cell.get(n), mid = i * 18;
      if (k === undefined) { h += `<path class="pf-dim" d="${Modes.sector(n, outer, d1)}"/>`; return; }
      const c = b.cells[k], won = b.line?.includes(k), [cx, cy] = pt(198, mid).split(" ");
      if (c.team === null) {
        h += `<path class="pf-open" d="${Modes.sector(n, outer + 3, d1 - 2)}"/>`;
        top += `<circle class="pf-target" cx="${cx}" cy="${cy}" r="18"/><text class="pf-num dark" ${xy(198, mid)}>${n}</text>`;
      } else {
        const now = fresh(old, b, k), [x, y] = pt(120, mid).split(" ");
        h += `<path class="pf-fill${now ? " pf-sweep" : ""}" d="${Modes.sector(n, outer, d1)}" fill="${teamCol(b, c.team)}"/>`;
        h += `<g transform="translate(${x} ${y}) scale(.44)">${symbol(c.team, now)}</g>`;
        top += `<circle class="pf-chip" cx="${cx}" cy="${cy}" r="17" fill="${teamCol(b, c.team)}"/><text class="pf-num" ${xy(198, mid)}>${n}</text>`;
        if (won) top += `<path class="pf-win${old && !old.line ? " pf-winnew" : ""}" d="${Modes.sector(n, outer + 3, d1 - 2)}"/>`;
      }
    });
    const k = b.cells.findIndex(c => isBull(c.target));
    if (k >= 0) {
      const c = b.cells[k];
      if (c.team === null) top += `<circle class="pf-open pf-bull" r="23"/>`;
      else {
        const now = fresh(old, b, k);
        top += `<g class="${now ? "pf-grow" : ""}"><circle class="pf-bulldisc" r="36" fill="${teamCol(b, c.team)}"/></g><g transform="scale(.58)">${symbol(c.team, now)}</g>`;
        if (b.line?.includes(k)) top += `<circle class="pf-win${old && !old.line ? " pf-winnew" : ""}" r="36"/>`;
      }
    }
    return `<g class="pf-on">${h}${top}</g>`;
  }

  function noughtsView(m, old) {
    const b = m.board, turn = teamOf(b, m.current);
    const team = t => `<div class="pf-team${t === turn ? " now" : ""}" style="--own:${teamCol(b, t)}">
      <svg class="pf-crest" viewBox="-50 -50 100 100" aria-hidden="true">${symbol(t, false)}</svg>
      <strong>Lag ${TEAM[t]}</strong>
      <ul>${(b.teams[t] ?? []).map(i => `<li class="${i === m.current ? "now" : ""}">${esc(m.players[i].name)}</li>`).join("")}</ul>
      <span class="pf-turn">${t === turn ? "Kastar nu" : ""}</span></div>`;
    const cells = b.cells.map((c, k) => {
      const taken = c.team !== null, won = b.line?.includes(k);
      return `<div class="pf-cell${taken ? " taken" : ""}${won ? " won" : ""}" style="${taken ? `--own:${teamCol(b, c.team)}` : ""}" aria-label="${label(c.target)}${taken ? `, lag ${TEAM[c.team]}` : ", ledig"}">
        <span>${label(c.target)}</span>${taken ? `<svg viewBox="-50 -50 100 100">${symbol(c.team, fresh(old, b, k))}</svg>` : ""}</div>`;
    }).join("");
    let line = "";
    if (b.line) {
      const at = k => [50 + (k % 3) * 100, 50 + Math.floor(k / 3) * 100];
      const [a, z] = [at(b.line[0]), at(b.line[2])], len = Math.hypot(z[0] - a[0], z[1] - a[1]);
      const ex = (z[0] - a[0]) / len * 34, ey = (z[1] - a[1]) / len * 34;
      line = `<svg class="pf-line${old && !old.line ? " pf-draw" : ""}" viewBox="0 0 300 300" aria-label="Tre i rad">${["under", "over"].map(c => `<path class="${c}" pathLength="1" d="M${a[0] - ex} ${a[1] - ey}L${z[0] + ex} ${z[1] + ey}"/>`).join("")}</svg>`;
    }
    return `<div class="pf-trerad">${team(0)}<div class="pf-mid"><div class="pf-grid">${cells}${line}</div>${b.boards > 1 ? `<small>Rutnät ${b.boards}</small>` : ""}</div>${team(1)}</div>`;
  }

  const table = (heads, cells) => [heads, cells];
  Modes.add("erovra", {
    name: "Erövra",
    about: "Träffa ett fält för att ta det, och träffa det igen för en tjockare mur (högst tre sköldar). Träffar på andras fält slår ner murarna och tar över; 25 lagar ditt svagaste fält och Bull är en bomb.",
    view: conquestView,
    board: conquest,
    headline: (m, i) => ({ big: String(m.board.players[i].fields), label: "fält" }),
    facts: (m, i) => [`<b>${m.board.players[i].shields}</b> sköldar`],
    summary: m => table(["Fält", "Sköldar", "Längsta kedja", "Pilar"], i => [m.board.players[i].fields, m.board.players[i].shields, m.board.players[i].chain, m.players[i].darts ?? "–"]),
  });
  Modes.add("trerad", {
    name: "Tre i rad",
    about: "Två lag tar rutor genom att träffa deras nummer, och mittenrutan är bull. Det lag som först får tre i rad vinner.",
    view: noughtsView,
    board: noughts,
    headline: (m, i) => ({ big: String(owned(m.board, teamOf(m.board, i))), label: `rutor, lag ${TEAM[teamOf(m.board, i)]}` }),
    facts: (m, i) => [`lag <b>${TEAM[teamOf(m.board, i)]}</b>`],
    summary: m => table(["Lag", "Lagets rutor", "Pilar"], i => [TEAM[teamOf(m.board, i)], owned(m.board, teamOf(m.board, i)), m.players[i].darts ?? "–"]),
  });
})();
