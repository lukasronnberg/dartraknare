"use strict";
/* Partylägen med banor: derby, tornet, ormar, limbo. Laddas efter lagen.js. */
(() => {
  const esc = Modes.esc, col = i => Modes.col(i);
  const still = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const n2 = v => +v.toFixed(2);
  const darts = (m, i) => m.board.players[i].darts ?? m.players[i].darts ?? "–";
  const marks = players => { // en bokstav per spelare, siffra om två börjar lika
    const first = players.map(p => [...p.name.trim()][0]?.toUpperCase() ?? "?");
    return first.map((f, i) => first.filter(g => g === f).length < 2 ? f : f + (i + 1));
  };

  /* ---------- Derby ---------- */
  // Varje djur: kropp (fylld), streck (hals, svans), ben [x, y, dx, längd], tjocklek och var jockeyn sitter
  const animals = [
    { name: "häst", body: "M24 30Q26 20 44 23L66 23Q76 22 76 32Q74 43 60 42H38Q24 43 24 30ZM66 26L80 8L85 1L87 8Q97 13 103 22Q103 29 95 27L85 22L76 36Z", lines: "M26 27Q12 26 7 42", legs: [[32, 38, -9, 26], [39, 39, 1, 25], [62, 39, 2, 25], [71, 37, 10, 25]], w: 6, seat: [52, 24] },
    { name: "struts", body: "M26 34Q28 19 48 22Q66 24 66 35Q62 47 45 46Q28 47 26 34ZM77 8a7 6 0 1 0 14 0a7 6 0 1 0 -14 0ZM89 6L104 11L89 13ZM28 30L10 20L18 33L7 36L28 40Z", lines: "M60 32Q80 36 82 10", legs: [[41, 43, -8, 23], [52, 43, 9, 23]], w: 5, seat: [46, 23] },
    { name: "gris", body: "M18 36Q18 19 46 20Q68 20 74 30L82 20L86 30Q94 34 94 39H102V51H92Q86 56 72 51Q62 56 40 55Q18 54 18 36Z", lines: "M19 34Q8 34 10 27Q13 22 16 28Q17 34 5 36", legs: [[30, 50, -5, 14], [42, 53, 1, 11], [62, 52, 1, 12], [72, 50, 6, 14]], w: 8, seat: [46, 21] },
    { name: "kanin", body: "M22 44Q22 25 48 27Q66 28 68 40Q66 55 44 55Q24 56 22 44ZM62 28Q64 18 76 19Q90 21 91 33Q88 42 74 40Q62 40 62 28ZM68 22Q56 -2 64 0Q72 3 76 20ZM76 20Q76 -3 83 0Q89 5 83 22ZM12 39a8 8 0 1 0 16 0a8 8 0 1 0 -16 0Z", lines: "", legs: [[34, 50, -15, 14], [44, 52, -5, 12], [62, 49, 9, 15], [66, 46, 17, 17]], w: 7, seat: [45, 28] },
    { name: "sköldpadda", body: "M18 48Q22 20 47 20Q72 20 76 48ZM76 42Q78 30 90 31Q102 32 101 41Q98 49 86 47L76 50ZM18 46L6 52L20 52Z", lines: "", legs: [[28, 47, -6, 16], [40, 48, 0, 15], [58, 48, 0, 15], [68, 47, 6, 16]], w: 10, seat: [46, 21] },
    { name: "ren", body: "M24 31Q28 22 48 25L68 25Q76 26 74 36Q70 45 56 43H38Q24 44 24 31ZM66 28L80 14Q94 13 101 23Q103 31 92 29L85 27L75 39Z", lines: "M82 15L76 2M79 8L70 5M86 14L92 1M90 6L100 4M25 29L17 22", legs: [[32, 40, -9, 24], [40, 41, 1, 23], [60, 41, 2, 23], [69, 39, 10, 23]], w: 5.5, seat: [50, 26] },
    { name: "kamel", body: "M20 38Q20 28 28 28Q33 8 42 26Q46 28 50 26Q58 8 65 28Q74 30 72 38Q68 46 55 44H33Q21 46 20 38ZM80 11Q82 4 90 6L103 11Q105 18 96 18L84 18Z", lines: "M68 38Q84 40 84 14M21 36Q12 40 12 50", legs: [[29, 42, -7, 22], [38, 43, 2, 21], [58, 43, 0, 21], [66, 41, 9, 22]], w: 5.5, seat: [46, 27] },
    { name: "tax", body: "M14 38Q16 28 32 30L68 30L76 19Q88 15 92 26L105 30Q105 38 94 38L84 39Q80 50 66 49H28Q14 50 14 38ZM78 18Q68 24 74 40Q84 40 84 24Z", lines: "M17 34Q8 30 7 17", legs: [[24, 46, -5, 18], [34, 47, 1, 17], [66, 47, 1, 17], [75, 45, 7, 19]], w: 7, seat: [46, 31] }
  ];
  function beast(i) {
    const a = animals[i % animals.length], [sx, sy] = a.seat;
    const legs = a.legs.map(([x, y, dx, len], k) => `<path class="pb-leg ${k % 2 ? "b" : "a"}" style="transform-origin:${x}px ${y}px" stroke-width="${a.w}" d="M${x} ${y}l${dx} ${len}"/>`).join("");
    const shape = `${legs}${a.lines ? `<path stroke-width="${a.w}" d="${a.lines}"/>` : ""}<path class="pb-body" d="${a.body}"/>`;
    const jockey = `<g class="pb-jockey" transform="translate(${sx} ${sy})"><path class="pb-rider" d="M-9 1Q-11 -11 3 -15L13 -11L19 -3L14 0L8 -6L3 -3L10 4L4 6Z"/><circle class="pb-rider" cx="10" cy="-18" r="6.5"/><path class="pb-cap" d="M3.500 -19Q4 -27 12 -26Q17 -24 17 -20L23 -19L17 -17.500Z"/></g>`;
    return `<svg class="pb-beast" viewBox="0 -4 110 70" aria-label="${a.name}" role="img"><g class="pb-halo">${shape}</g><g class="pb-coat">${shape}</g>${jockey}</svg>`;
  }
  const ICON = { // framåtpilar, tjuvmask och stoppskylt
    gasa: `<path d="M-6 0L0 -6L6 0M-6 6L0 0L6 6"/>`,
    sno: `<path class="solid" d="M-9 -3Q0 -6 9 -3Q10 4 5 4Q2 4 0 1Q-2 4 -5 4Q-10 4 -9 -3Z"/><circle class="hole" cx="-4.500" cy="-.5" r="1.600"/><circle class="hole" cx="4.500" cy="-.5" r="1.600"/>`,
    bromsa: `<path d="M-7 0H7"/>`,
  };
  function derby(m, old) {
    const b = m.board, len = b.length;
    const tag = marks(m.players), rows = b.players.map((p, i) => {
      const was = old?.players[i], d = was ? p.pos - was.pos : 0, now = i === m.current;
      const at = v => n2(Math.min(v, len) / len * 100);
      const win = p.pos >= len;
      return `<div class="pb-lane${now ? " now" : ""}${win ? " won" : ""}" style="--own:${col(i)}">
        <b class="pb-nr" aria-label="Fält ${p.numbers.join(", ")}">${esc(tag[i])}</b><span class="pb-name">${esc(m.players[i].name)}</span>
        <div class="pb-track" style="--len:${len}">${Array.from({ length: Math.ceil(len / b.fence) - 1 }, (_, k) => `<i class="pb-fence${p.safe >= (k + 1) * b.fence ? " past" : ""}" style="--x:${n2((k + 1) * b.fence / len * 100)}"></i>`).join("")}<div class="pb-run${d ? d > 0 ? " pb-fwd" : " pb-back" : ""}" style="transform:translateX(${at(p.pos)}%);--from:${was ? at(was.pos) : at(p.pos)}%"><div class="pb-mount">${beast(i)}</div>${d ? `<span class="pb-delta${d < 0 ? " minus" : ""}">${d > 0 ? "+" : "−"}${Math.abs(d)}</span>` : ""}</div></div>
        <span class="pb-pos"><b>${p.pos}</b>/${len}</span></div>`;
    }).join("");
    const key = [["gasa", "Du går fram"], ["sno", "Sno från främsta rivalen"], ["bromsa", "Främsta rivalen backar"]].filter(([k]) => Object.values(b.fields).includes(k));
    return `<div class="pb-race"><div class="pb-derby" style="--n:${b.players.length}">${rows}<i class="pb-finish" aria-label="Mål"></i></div>
      <ul class="pb-key">${key.map(([k, t]) => `<li><svg viewBox="-14 -14 28 28" class="pb-spec ${k}"><g class="pb-badge"><circle r="12.500"/>${ICON[k]}</g></svg>${t}</li>`).join("")}<li><i class="pb-fence past"></i>Hit backar du som längst</li></ul></div>`;
  }
  function derbyBoard(m, old) {
    const tag = marks(m.players), [, , , t1, d0] = Modes.radii(), r = (t1 + d0) / 2, order = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
    const last = old && (m.turn ?? []).at(-1)?.field;
    return Object.entries(m.board.fields).map(([n, who]) => {
      const a = order.indexOf(+n) * 18 * Math.PI / 180, own = typeof who === "number", hit = last && last !== "BULL" && last.slice(1) === n;
      return `<g class="${own ? "pb-own" : `pb-spec ${who}`}${who === m.current ? " now" : ""}${hit ? " pb-flash" : ""}"><path d="${Modes.sector(n)}"${own ? ` style="fill:${col(who)}"` : ""}/><g class="pb-badge" transform="translate(${n2(r * Math.sin(a))} ${n2(-r * Math.cos(a))})"><circle r="13"${own ? ` style="fill:${col(who)}"` : ""}/>${own ? `<text y="1">${esc(tag[who])}</text>` : ICON[who]}</g></g>`;
    }).join("");
  }

  /* ---------- Riv tornet ---------- */
  const STEP = 10;
  let seenRas = null;
  // Våning k (0 längst ned) är full eller delvis kvar; h är höjden i poäng
  const storeys = h => Array.from({ length: Math.ceil(h / STEP) }, (_, k) => [k, Math.min(STEP, h - k * STEP)]);
  // part = 0 eller 1: en halv våning, så att bitarna som flyger inte blir långa plankor
  function brick(k, h, w, base, cls = "", style = "", part = null) {
    const y = base - k * STEP - h, x = part === 1 ? 0 : -w / 2, seam = k % 2 ? [.3, .7] : [.5];
    if (part !== null) return `<g class="pb-brick ${cls}" style="${style}"><rect x="${x}" y="${n2(y)}" width="${w / 2}" height="${n2(h)}"/></g>`;
    return `<g class="pb-brick ${cls}" style="${style}"><rect x="${x}" y="${n2(y)}" width="${w}" height="${n2(h)}"/>${h > 4 ? seam.map(s => `<path d="M${n2(x + w * s)} ${n2(y)}v${n2(h)}"/>`).join("") : ""}</g>`;
  }
  function tornet(m, old) {
    const b = m.board, n = b.players.length, max = b.height ?? 180;
    const ras = (m.turn ?? []).find(d => d.effect === "Ras!");
    const fresh = ras && old && ras.id !== seenRas;
    if (ras) seenRas = ras.id;
    const W = n <= 2 ? 150 : n <= 4 ? 112 : 84, w = W * .72, base = max + 30;
    const cols = b.players.map((p, i) => {
      const was = old?.players[i], fell = fresh && i === m.current && was;
      const hit = was && !fell && p.left < was.left, grow = was && !fell && p.left > was.left;
      let h = `<path class="pb-ground" d="M${-W / 2} ${base + 3}H${W / 2}"/><rect class="pb-ghost" x="${-w / 2}" y="${base - max}" width="${w}" height="${max}"/>`;
      storeys(p.left).forEach(([k, s]) => {
        if (fell) h += brick(k, s, w, base, "pb-rise", `animation-delay:${n2(.85 + k * .035)}s`);
        else if (grow && k * STEP + s > was.left) h += brick(k, s, w, base, "pb-rise", `animation-delay:${n2(Math.max(0, k - was.left / STEP) * .04)}s`);
        else h += brick(k, s, w, base);
      });
      const side = k => k % 2 ? 1 : -1;
      if (hit) storeys(was.left).forEach(([k, s]) => { // de rivna våningarna flyger iväg
        const low = Math.max(k * STEP, p.left), top = k * STEP + s;
        if (top > low) for (const part of [0, 1]) h += `<g transform="translate(0 ${-(low - k * STEP)})">${brick(k, top - low, w, base, "pb-fly", `--dx:${(part ? 1 : -1) * (W * .42 + (k * 17) % 31)}px;--dy:${-14 - (k * 11 + part * 19) % 40}px;--r:${(part ? 1 : -1) * (60 + (k * 37) % 120)}deg;animation-delay:${n2((was.left / STEP - k) * .022)}s`, part)}</g>`;
      });
      if (fell) storeys(was.left).forEach(([k, s]) => {
        for (const part of [0, 1]) h += brick(k, s, w, base, "pb-fall", `--dx:${(part ? 1 : -1) * (3 + (k * 13 + part * 7) % (W * .3))}px;--dy:${n2(k * STEP * .93)}px;--r:${side(k + part) * (15 + (k * 29 + part * 40) % 75)}deg;animation-delay:${n2(k * .012)}s`, part);
      });
      const top = base - p.left;
      const flag = `<path d="M0 ${top}v-24"/><path class="pb-cloth" d="M0 ${top - 24}l20 6.500l-20 6.500Z"/>`;
      h += p.left > 0 ? `<g class="pb-flag${hit ? " pb-drop" : fell || grow ? " pb-late" : ""}" style="--from:${hit ? p.left - was.left : 0}px">${flag}</g>`
        : `<path class="pb-rubble" d="M${-w / 2} ${base}L${-w * .3} ${base - 9}L${-w * .12} ${base - 3}L${w * .06} ${base - 14}L${w * .22} ${base - 4}L${w * .37} ${base - 10}L${w / 2} ${base}Z"/>`;
      if (fell) h += `<g class="pb-dust">${[-.42, -.2, .05, .28, .45].map((q, k) => `<circle cx="${n2(q * W)}" cy="${base - 8 - (k % 2) * 9}" r="${11 + (k % 3) * 4}"/>`).join("")}</g>`;
      const busted = ras && i === m.current;
      return `<div class="pb-col${i === m.current ? " now" : ""}${fell ? " pb-shake" : ""}" style="--own:${col(i)}">
        <b class="pb-left${was && was.left !== p.left || fell ? " pb-bump" : ""}">${p.left}</b>
        <div class="pb-site"><svg viewBox="${-W / 2} 0 ${W} ${base + 6}" preserveAspectRatio="xMidYMax meet" role="img" aria-label="${p.left} av ${max} kvar">${h}</svg>${busted || p.left === 0 ? `<em class="pb-shout">${busted ? "Ras!" : "Rivet!"}</em>` : ""}</div>
        <span class="pb-name">${esc(m.players[i].name)}</span></div>`;
    }).join("");
    return `<div class="pb-tornet${n > 4 ? " tight" : ""}" style="--n:${n}">${cols}</div>`;
  }

  /* ---------- Ormar och stegar ---------- */
  const CW = 132, CH = 134, LEFT = 100, COLS = 9, ROWS = 4; // ruta och startfältets bredd
  const mid = s => {
    if (s <= 0) return [LEFT / 2, (ROWS - .5) * CH - 14];
    const k = Math.min(36, s) - 1, row = Math.floor(k / COLS), c = row % 2 ? COLS - 1 - k % COLS : k % COLS;
    return [LEFT + (c + .5) * CW, (ROWS - .5 - row) * CH];
  };
  function snakeAt(from, to) { // punkt längs ormen, 0 = huvudet
    const [x0, y0] = mid(from), [x1, y1] = mid(to), dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy);
    const waves = Math.max(1, Math.round(len / 230)), amp = Math.min(17, len / 11);
    return t => {
      const s = Math.sin(t * Math.PI * 2 * waves) * amp * Math.min(1, 4 * t, 4 * (1 - t));
      return [x0 + dx * t - dy / len * s, y0 + dy * t + dx / len * s];
    };
  }
  function snake(from, to) {
    const at = snakeAt(from, to), pts = Array.from({ length: 41 }, (_, i) => at(i / 40));
    const line = a => "M" + a.map(p => `${n2(p[0])} ${n2(p[1])}`).join("L");
    const [hx, hy] = pts[0], [qx, qy] = pts[2], ang = n2(Math.atan2(hy - qy, hx - qx) * 180 / Math.PI);
    return `<g class="pb-snake"><path class="edge" d="${line(pts.slice(0, 34))}"/><path class="edge thin" d="${line(pts.slice(32))}"/><path class="skin thin" d="${line(pts.slice(32))}"/><path class="skin" d="${line(pts.slice(0, 34))}"/><path class="spots" d="${line(pts.slice(2, 32))}"/>
      <g transform="translate(${n2(hx)} ${n2(hy)}) rotate(${ang})"><path class="tongue" d="M20 0h16l8 -6M36 0l8 6"/><ellipse class="head" rx="25" ry="18"/><circle class="eye" cx="6" cy="-8" r="6"/><circle class="eye" cx="6" cy="8" r="6"/><circle class="pupil" cx="8" cy="-8" r="3"/><circle class="pupil" cx="8" cy="8" r="3"/></g></g>`;
  }
  function ladder(from, to) {
    const [x0, y0] = mid(from), [x1, y1] = mid(to), dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy);
    const ox = -dy / len * 19, oy = dx / len * 19, rungs = Math.max(2, Math.round(len / 34));
    let d = `M${n2(x0 + ox)} ${n2(y0 + oy)}L${n2(x1 + ox)} ${n2(y1 + oy)}M${n2(x0 - ox)} ${n2(y0 - oy)}L${n2(x1 - ox)} ${n2(y1 - oy)}`;
    for (let i = 1; i < rungs; i++) d += `M${n2(x0 + dx * i / rungs + ox)} ${n2(y0 + dy * i / rungs + oy)}l${n2(-2 * ox)} ${n2(-2 * oy)}`;
    return `<g class="pb-ladder"><path class="edge" d="${d}"/><path class="wood" d="${d}"/></g>`;
  }
  function spots(b) { // flera på samma ruta får egen plats
    const where = b.players.map(p => Math.max(0, Math.min(36, p.pos)));
    return where.map((s, i) => {
      const k = where.slice(0, i).filter(v => v === s).length, count = where.filter(v => v === s).length;
      const [x, y] = mid(s);
      if (!s) return [x + (count > 3 ? (k % 2 ? 23 : -23) : 0), y - Math.floor(count > 3 ? k / 2 : k) * (count > 3 ? 50 : 52)];
      const per = count > 4 ? 4 : count, row = Math.floor(k / per), wide = Math.min(per, count - row * per);
      return [x + (k % per - (wide - 1) / 2) * (count > 2 ? 31 : 44), y + (count > 4 ? (row ? 23 : -23) : 0)];
    });
  }
  function route(path, jumps) { // nyckelpunkter: hopp ruta för ruta, sedan stege eller orm
    const steps = [];
    for (let i = 1; i < path.length; i++) {
      const a = path[i - 1], z = path[i];
      if (+jumps[a] === z) steps.push({ jump: [a, z] });
      else for (let s = a; s !== z; ) { s += Math.sign(z - s); steps.push({ hop: [s - Math.sign(z - a), s] }); }
    }
    return steps;
  }
  function travel(token, path, jumps, end) {
    const steps = route(path, jumps);
    if (!steps.length || still() || !token?.animate) return;
    const frames = [], point = (p, ms, scale = 1) => frames.push({ x: p[0], y: p[1], ms, scale });
    point(mid(path[0]), 0);
    steps.forEach(({ hop, jump }) => {
      if (hop) {
        const a = mid(hop[0]), z = mid(hop[1]);
        point([(a[0] + z[0]) / 2, (a[1] + z[1]) / 2 - 34], 90, 1.18);
        point(z, 90);
      } else {
        const [a, z] = jump, down = z < a, at = down ? snakeAt(a, z) : null, p = mid(a), q = mid(z);
        point(p, 220);
        for (let i = 1; i <= 16; i++) {
          const t = i / 16;
          point(down ? at(t) : [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t], down ? 50 : 45, down ? .9 : i % 2 ? 1.15 : 1);
        }
      }
    });
    point(end, 120);
    let t = 0;
    const total = frames.reduce((a, f) => a + f.ms, 0);
    token.animate(frames.map(f => ({ transform: `translate(${n2(f.x)}px,${n2(f.y)}px) scale(${f.scale})`, offset: Math.min(1, (t += f.ms) / total) })), { duration: total, easing: "linear" });
  }
  const stepsFor = [["Enkel", 1], ["Dubbel", 2], ["Trippel", 3], ["25", 4], ["Bull", 6]];
  let ormarDrawn = 0;
  function ormar(m, old) {
    const b = m.board, tag = marks(m.players), at = spots(b), id = ++ormarDrawn;
    let h = "";
    for (let s = 1; s <= 36; s++) {
      const [x, y] = mid(s), row = Math.floor((s - 1) / COLS);
      const to = +b.jumps[s] || 0, kind = s === 36 ? " goal" : to > s ? " up" : to ? " down" : (s + row) % 2 ? " alt" : "";
      h += `<rect class="pb-cell${kind}" x="${x - CW / 2}" y="${y - CH / 2}" width="${CW}" height="${CH}"/>`;
    }
    // Rutorna som nästa pil kan ge, så att man slipper räkna
    const from = b.players[m.current].pos, open = m.winner == null && !(m.full ?? m.turn.length >= 3), reach = new Map();
    if (open) for (const [name, v] of stepsFor) { const s = Math.min(36, from + v); reach.set(s, [...(reach.get(s) ?? []), name]); }
    for (const s of reach.keys()) {
      const [x, y] = mid(s);
      h += `<rect class="pb-reach" x="${x - CW / 2 + 5}" y="${y - CH / 2 + 5}" width="${CW - 10}" height="${CH - 10}" rx="7"/>`;
    }
    h += `<text class="pb-start" x="${LEFT / 2 - 4}" y="${ROWS * CH - 6}">Start</text>`;
    const jumps = Object.entries(b.jumps).map(([a, z]) => [+a, z]);
    jumps.forEach(([a, z]) => { if (z > a) h += ladder(a, z); });
    jumps.forEach(([a, z]) => { if (z < a) h += snake(a, z); });
    for (let s = 1; s <= 36; s++) {
      const [x, y] = mid(s);
      h += `<text class="pb-sq${s === 36 ? " goal" : ""}" x="${x - CW / 2 + 9}" y="${y - CH / 2 + 40}">${s}</text>`;
      const to = +b.jumps[s];
      if (to) h += `<g class="pb-to ${to > s ? "up" : "down"}" transform="translate(${x + CW / 2 - 39} ${y - CH / 2 + 25})"><rect x="-33" y="-17" width="66" height="34" rx="7"/><path d="${to > s ? "M-20 6l8-13 8 13z" : "M-20-6l8 13 8-13z"}"/><text x="11" y="1">${to}</text></g>`;
    }
    const [gx, gy] = mid(36);
    h += `<path class="pb-goalflag" d="M${gx + 20} ${gy + 30}v-62l36 12l-36 12"/>`;
    const order = [...m.players.keys()].sort((a, z) => (a === m.current) - (z === m.current));
    let mover = -1;
    for (const i of order) {
      const [x, y] = at[i], p = b.players[i];
      const moved = old && old.players[i].pos !== p.pos;
      if (moved) mover = i;
      h += `<g class="pb-token${i === m.current ? " now" : ""}${moved ? " pb-changed" : ""}" data-p="${i}" style="transform:translate(${n2(x)}px,${n2(y)}px)"><title>${esc(m.players[i].name)}</title><circle r="27" style="fill:${col(i)}"/><text y="2">${esc(tag[i])}</text></g>`;
    }
    for (const [s, names] of reach) {
      const [x, y] = mid(s), text = names[0], w = text.length * 15 + 20; // flera kan nå målet: den lättaste visas
      h += `<g class="pb-by" transform="translate(${x} ${y + CH / 2 - 22})"><rect x="${-w / 2}" y="-17" width="${w}" height="34" rx="7"/><text y="0">${text}</text></g>`;
    }
    if (mover >= 0) {
      const p = b.players[mover], was = old.players[mover].pos;
      const path = p.path?.length > 1 && p.path[0] === was ? p.path : null;
      // en rättning eller ångring har ingen väg: flytta direkt
      if (path) queueMicrotask(() => travel(document.querySelector(`.pb-ormar[data-d="${id}"] [data-p="${mover}"]`), path, b.jumps, at[mover]));
    }
    return `<div class="pb-ormar" data-d="${id}"><svg viewBox="-3 -3 ${LEFT + COLS * CW + 6} ${ROWS * CH + 6}" preserveAspectRatio="xMinYMid meet" role="img" aria-label="Bana 1 till 36 med stegar och ormar">${h}</svg></div>`;
  }
  function ormarBoard(m) {
    const b = m.board, pos = b.players[m.current].pos;
    let best = null;
    for (const [name, v] of stepsFor) {
      const to = v + pos >= 36 ? 36 : b.jumps[pos + v] ?? pos + v;
      if (v > 1 && to > pos + v && to > (best?.to ?? 0) || v > 1 && to === 36 && !best) best = { name, v, to };
    }
    if (!best || m.winner != null) return "";
    const [bull, outer, t0, t1, d0, d1] = Modes.radii();
    const [r0, r1] = best.v === 2 ? [d0, d1] : best.v === 3 ? [t0, t1] : best.v === 4 ? [bull, outer] : [0, bull];
    const text = `${best.name}: ${best.to === 36 ? "i mål" : `upp till ${best.to}`}`, w = text.length * 8.4 + 24;
    return `<g class="pb-hint"><circle r="${n2((r0 + r1) / 2)}" style="stroke-width:${n2(r1 - r0)}"/><circle class="rim" r="${n2(r1 + 1.5)}"/>${r0 ? `<circle class="rim" r="${n2(r0 - 1.5)}"/>` : ""}<g transform="translate(0 56)"><rect x="${-w / 2}" y="-14" width="${w}" height="28" rx="5"/><text y="1">${text}</text></g></g>`;
  }

  /* ---------- Limbo ---------- */
  const FLOOR = 282, POLE = 300, LX = 170, RX = 440;
  const height = bar => 58 + Math.max(0, Math.min(60, bar)) / 60 * 200; // ribbans höjd över golvet
  // En figur av tjocka streck: två lager ger en ljus kontur runt hela silhuetten
  function person(lines, head, r, w, color, cls = "", style = "") {
    const part = extra => lines.map(([d, k]) => `<path d="${d}" stroke-width="${n2(w * k + extra)}"/>`).join("");
    return `<g class="pb-person ${cls}" style="--own:${color};${style}"><g class="pb-halo">${part(7)}<circle cx="${head[0]}" cy="${head[1]}" r="${n2(r + 3.5)}"/></g><g class="pb-coat">${part(0)}<circle cx="${head[0]}" cy="${head[1]}" r="${n2(r)}"/></g></g>`;
  }
  function leaner(h, color, cls, style) {
    const T = Math.max(30, h - 24), w = Math.max(11, Math.min(30, T / 6)), y = v => n2(FLOOR - v);
    const knee = Math.min(96, T * .8), hip = Math.min(100, T * .52), neck = Math.min(150, T * .76);
    return person([
      [`M318 ${y(hip)}L372 ${y(knee)}L352 ${y(5)}h20`, .7], [`M314 ${y(hip)}L398 ${y(knee * .9)}L404 ${y(5)}h20`, .7],
      [`M316 ${y(hip)}L246 ${y(neck)}`, 1],
      [`M256 ${y(neck)}Q232 ${y(T * .35)} 196 ${y(T * .42)}`, .45], [`M256 ${y(neck)}Q278 ${y(T * .98)} 312 ${y(T * .92)}`, .45]
    ], [218, y(neck + Math.min(8, T * .04))], Math.max(12, Math.min(24, T / 7)), w, color, cls, style);
  }
  const cheer = (color, cls, style) => person([["M500 204L482 242L486 276h-12", .7], ["M502 204L522 242L520 276h16", .7], ["M501 206L501 150", 1], ["M499 158L470 138L466 108", .48], ["M503 158L532 138L536 108", .48]], [501, 118], 21, 26, color, cls, style);
  const sprawl = (color, cls, style) => person([["M322 266L364 228L400 250", .7], ["M322 268L380 262L420 232", .7], ["M318 266L244 266", 1], ["M258 266L220 230", .45], ["M262 270L214 276", .45]], [206, 260], 21, 26, color, cls, style);
  const polebar = y => `<g class="pb-rod"><rect x="${LX - 30}" y="${y - 7}" width="${RX - LX + 60}" height="14" rx="7"/><path d="${Array.from({ length: 9 }, (_, i) => `M${LX - 8 + i * 33} ${y - 6}l-9 12`).join("")}"/></g>`;
  function stand(x, y) {
    return `<g class="pb-stand"><path d="M${x} ${FLOOR}V36M${x - 26} ${FLOOR}h52"/><circle cx="${x}" cy="34" r="8"/></g>`;
  }
  const peg = y => `<g class="pb-pegs">${[LX, RX].map(x => `<rect x="${x - 11}" y="${y + 6}" width="22" height="9" rx="3"/>`).join("")}</g>`;
  const glass = "M3 3H21L18.6 30Q18.5 32 16.5 32H7.5Q5.5 32 5.400 30Z";
  const beer = `<path class="beer" d="M4.2 9H19.8L18 29.500H6Z"/><path class="foam" d="M3.4 10Q2 5.500 6.500 5.500Q8 1.500 12 3.500Q16 1 17.500 5Q22 5 20.600 10Q17 12 15 9.500Q12 12.500 9 9.800Q6 12 3.4 10Z"/>`;
  const glasses = (left, was, max) => `<div class="pb-glasses" role="img" aria-label="${left} av ${max} liv">${Array.from({ length: max }, (_, i) =>
    `<svg viewBox="0 0 24 34"><path class="glass${i < left ? " full" : ""}" d="${glass}"/>${i < left ? beer : i < was ? `<g class="lg-drop">${beer}</g>` : ""}</svg>`).join("")}</div>`;
  function limbo(m, old) {
    const b = m.board, max = m.rules.lives ?? 3, me = m.current, color = col(me);
    const full = m.full ?? (m.turn?.length ?? 0) >= 3;
    const done = full ? b.last : null; // hur rundan som just kastats gick
    const event = old && done && (old.bar !== b.bar || old.players[me].lives !== b.players[me].lives);
    const y = n2(FLOOR - height(b.bar)), was = event ? n2(FLOOR - height(old.bar)) : y;
    let scene = `<path class="pb-floor" d="M20 ${FLOOR + 3}H580"/>${stand(LX, y)}${stand(RX, y)}`;
    if (done === "pass") {
      scene += `<g${event ? ` class="pb-lower" style="--from:${n2(was - y)}px"` : ""}>${peg(y)}${polebar(y)}</g>`;
      if (event) scene += leaner(height(old.bar), color, "pb-under");
      scene += cheer(color, event ? "pb-arrive" : "");
    } else if (done === "fail") {
      scene += peg(y) + (event ? `<g class="pb-newpole">${polebar(y)}</g>` : polebar(y));
      if (event) scene += leaner(height(old.bar), color, "pb-crash");
      scene += sprawl(color, event ? "pb-flop" : "");
      scene += `<g class="pb-fallen${event ? " pb-knock" : ""}" style="--drop:${n2(FLOOR - 7 - was)}px">${polebar(was)}</g>`;
    } else {
      const moved = old && old.bar !== b.bar;
      scene += peg(y) + polebar(y);
      scene += b.players[me].out ? "" : leaner(height(b.bar), color, old && !moved && old.sum !== b.sum ? "pb-inch" : "");
    }
    const changed = old && old.bar !== b.bar;
    const status = done === "pass" ? ["Klarat!", `ny ribba ${b.bar}`] : done === "fail" ? ["Rev ribban!", "ett liv mindre"]
      : [b.sum ? `Summa ${b.sum}` : "Kom under", b.bar - 1 - b.sum >= 0 ? (b.sum ? `högst ${b.bar - 1 - b.sum} till` : `högst ${b.bar - 1} poäng`) : "för högt"];
    const cards = b.players.map((p, i) => {
      const before = old?.players[i];
      return `<li class="${[i === me && "now", p.out && "out", before && before.lives !== p.lives && "pb-changed"].filter(Boolean).join(" ")}" style="--own:${col(i)}"><span class="pb-name">${esc(m.players[i].name)}</span>${p.out ? `<em>Ute</em>` : glasses(p.lives, before ? before.lives : p.lives, max)}</li>`;
    }).join("");
    return `<div class="pb-limbo"><svg class="pb-scene" viewBox="0 0 600 292" preserveAspectRatio="xMidYMax meet" role="img" aria-label="Ribban på ${b.bar}">${scene}</svg>
      <div class="pb-call"><small>Under</small><b class="pb-bar${changed ? " pb-bump" : ""}">${b.bar}</b><strong class="${done ?? ""}${event ? " pb-late" : ""}">${status[0]}</strong><span>${status[1]}</span></div><ul class="pb-lives" style="--n:${b.players.length}">${cards}</ul></div>`;
  }

  /* ---------- Anmälan ---------- */
  Modes.add("derby", {
    name: "Derby",
    about: "Dina fält, gasa och bull tar dig framåt. Motståndarnas fält hjälper dem. Masken snor steg från din främsta rival, stoppskylten skickar rivalen bakåt. Ett passerat staket är säkrat.",
    view: derby, board: derbyBoard,
    headline: (m, i) => ({ big: String(m.board.players[i].pos), label: `av ${m.board.length} steg` }),
    facts: (m, i) => [`fält <b>${m.board.players[i].numbers.join(", ")}</b>`],
    summary: m => [["Fält", "Steg", "Pilar"], i => [m.board.players[i].numbers.join(", "), m.board.players[i].pos, darts(m, i)]]
  });
  Modes.add("tornet", {
    name: "Riv tornet",
    about: "Riv ditt torn på 180 poäng, först till exakt noll vinner. Går du under noll rasar rundan och tornet byggs upp igen.",
    view: tornet, board: () => "",
    headline: (m, i) => ({ big: String(m.board.players[i].left), label: "kvar att riva" }),
    facts: (m, i) => [`<b>${(m.board.height ?? 180) - m.board.players[i].left}</b> rivet`],
    summary: m => [["Kvar", "Rivet", "Pilar"], i => [m.board.players[i].left, (m.board.height ?? 180) - m.board.players[i].left, darts(m, i)]]
  });
  Modes.add("ormar", {
    name: "Ormar och stegar",
    about: "Enkel ger 1 steg, dubbel 2, trippel 3, 25 ger 4 och bull 6. Stegar lyfter, ormar drar ner, först till 36 vinner.",
    view: ormar, board: ormarBoard,
    headline: (m, i) => ({ big: String(m.board.players[i].pos), label: m.board.players[i].pos ? "ruta av 36" : "vid start" }),
    facts: (m, i) => [`<b>${36 - Math.min(36, m.board.players[i].pos)}</b> steg kvar`],
    summary: m => [["Ruta", "Pilar"], i => [m.board.players[i].pos, darts(m, i)]]
  });
  Modes.add("limbo", {
    name: "Limbo",
    about: "Rundans summa måste bli lägre än ribban, och din summa blir nästa ribba. Miss räknas som 20, sist kvar vinner.",
    view: limbo, board: () => "",
    headline: (m, i) => { const p = m.board.players[i]; return { big: String(p.lives), label: p.out ? "utslagen" : "liv kvar" }; },
    facts: (m, i) => m.board.players[i].out ? ["<b>utslagen</b>"] : [],
    summary: m => [["Liv kvar", "Ute", "Pilar"], i => [m.board.players[i].lives, m.board.players[i].out ? "Ja" : "Nej", darts(m, i)]]
  });
})();
