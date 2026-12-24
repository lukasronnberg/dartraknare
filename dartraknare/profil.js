"use strict";
/* Statistiksidan: profiler, spridning och strategi. */
const Profile = {
  list: [], name: null, data: null, tab: "oversikt", view: "alla", left: 40,
  TABS: { oversikt: "Översikt", niva: "Nivå", traffbild: "Träffbild", teknik: "Pilens vinkel", strategi: "Strategi", matcher: "Historik" },

  async load() {
    try { this.list = await (await fetch("/profiles")).json(); } catch { this.list = []; }
  },
  /* Sparade namn som knappar när en match startas. */
  async chips(fetchNew = true) {
    if (fetchNew) await this.load();
    const used = names.map(n => n.trim().toLowerCase());
    $("known").innerHTML = this.list.filter(p => !used.includes(p.name.toLowerCase())).map(p => `<button type="button" class="quiet" data-player="${esc(p.name)}">${esc(p.name)}<small class="lv">Nivå ${p.level}</small></button>`).join("");
    $("known").hidden = !$("known").innerHTML;
  },
  async open(name) {
    await this.load();
    const has = n => this.list.some(p => p.name === n);
    this.name = has(name) ? name : has(this.name) ? this.name : [...this.list].sort((a, b) => b.darts - a.darts)[0]?.name ?? null;
    await this.show();
  },
  async show() {
    this.data = null;
    if (this.name) try {
      const r = await fetch(`/profile?name=${encodeURIComponent(this.name)}`);
      this.data = r.ok ? await r.json() : null;
    } catch {}
    this.draw();
  },
  draw() {
    const seg = (group, items, now) => items.map(([v, t]) => `<label><input type="radio" name="${group}" value="${esc(v)}" ${v === now ? "checked" : ""}><span>${esc(t)}</span></label>`).join("");
    $("p-who").innerHTML = seg("p-who", this.list.map(p => [p.name, p.name]), this.name);
    $("p-who").hidden = !this.list.length;
    $("p-tabs").innerHTML = seg("p-tab", Object.entries(this.TABS), this.tab);
    $("p-tabs").hidden = !this.data;
    this.tip();
    $("p-remove").innerHTML = this.name ? `<button class="quiet" data-p="reset">Nollställ statistiken</button><button class="quiet" data-p="delete">Ta bort kontot</button>` : "";
    $("p-body").innerHTML = !this.name ? `<p class="p-empty">Skapa en profil med ett namn, eller starta en match. Alla som spelar får en profil, och varje kast sparas där.</p>`
      : !this.data ? `<p class="p-empty">Det gick inte att hämta statistiken. Kontrollera att spelet är igång i Terminal.</p>`
      : !this.data.overview.darts && !this.data.drills.length && !["matcher", "niva"].includes(this.tab) ? `<p class="p-empty">${esc(this.name)} har inte kastat än. Starta en match med namnet, så fylls sidan på för varje pil.</p>` : this[this.tab]();
  },
  tip(text, x, y) {
    const t = $("p-tip");
    t.hidden = !text;
    if (!text) return;
    t.textContent = text;
    const box = $("profile").getBoundingClientRect();
    t.style.left = Math.min(x - box.left + 14, box.width - t.offsetWidth - 12) + "px";
    t.style.top = y - box.top + 16 + "px";
  },

  /* ---------- Översikt ---------- */
  oversikt() {
    const o = this.data.overview, pct = (a, b) => b ? `${Math.round(100 * a / b)} %` : "–";
    const facts = [["Första nio pilarna", num(o.nine)], ["Vunna matcher", `${o.won} av ${o.finished}`], ["Vunna leg", `${o.legs} av ${o.of}`], ["Högsta runda", o.high],
      ["Bästa leg", o.best_leg ? `${o.best_leg.darts} pilar (${o.best_leg.start})` : "–"], ["Högsta utgång", o.best_out || "–"], ["Satta utgångar", o.attempts ? `${pct(o.outs, o.attempts)} (${o.outs} av ${o.attempts})` : "–"], ["Pilar utan poäng", pct(o.misses, o.darts)]];
    const kinds = { strong: "Styrkor", weak: "Att jobba på", plan: "Så får du mer poäng" };
    const groups = Object.entries(kinds).map(([k, t]) => [t, this.data.insights.filter(i => i.kind === k)]).filter(g => g[1].length);
    return `<div class="p-lead"><p class="p-avg"><b>${num(o.avg)}</b><span>poäng per runda i snitt<br>${o.darts} pilar i ${o.matches} ${o.matches === 1 ? "match" : "matcher"}</span></p>
      <dl class="p-facts">${facts.map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl></div>
      ${this.waiting()}
      <div class="p-cols">${groups.map(([t, list]) => `<section><h3>${t}</h3>${list.map(i => `<h4>${esc(i.title)}</h4><p>${esc(i.text)}</p>`).join("")}</section>`).join("")}</div>
      <div class="p-two"><section><h3>Snitt per match</h3>${this.trend()}</section><section><h3>Rundor efter poäng</h3>${this.bars(this.data.bins.map(b => [b.from === b.to ? b.from : `${b.from}–${b.to}`, b.n, `${b.n} rundor`]))}</section></div>`;
  },
  /* ---------- Nivå ---------- */
  niva() {
    const { level, badges, skills } = this.data, known = skills.filter(s => s.stage);
    return `${Training.levelCard(level)}
      <section class="p-skills"><h3>Färdigheter</h3>${known.length ? `<table class="p-table">${skills.map(s => `<tr><th scope="row">${esc(s.name)}</th><td>${s.stage ? `Steg ${s.stage} av 10` : "Inte mätt än"}</td><td>${s.trend > 0 ? "På väg upp" : s.trend < 0 ? "Behöver mer träning" : ""}</td></tr>`).join("")}</table>` : `<p class="p-dim">Färdigheterna mäts när du kör ditt första träningspass med coachen.</p>`}</section>
      <h3>Milstolpar</h3>${Training.badges(badges)}
      <p class="p-dim">Matcher, siktövningar och träningspass ger XP när kameran har läst av minst hälften av pilarna.</p>`;
  },
  waiting() {
    const s = this.data.spread;
    return s.cov ? "" : `<p class="p-note">Spridning och strategiråd visas efter ${s.need} pilar mot en trippel, en dubbel eller bull. Nu finns ${s.n}. Bara pilar som kameran har läst av räknas, inte de som klickats in eller rättats. Snabbast går det med en siktövning.</p>`;
  },
  trend() {
    const g = this.data.games.filter(x => x.avg !== null).reverse();
    if (g.length < 2) return `<p class="p-dim">Visas efter två matcher.</p>`;
    const w = 520, h = 190, top = Math.max(30, Math.ceil(Math.max(...g.map(x => x.avg)) / 20) * 20);
    const x = i => 34 + i * (w - 60) / (g.length - 1), y = v => h - 24 - v * (h - 44) / top;
    const last = g.at(-1);
    return `<svg class="p-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Snitt per match, senast ${num(last.avg)}">${[0, top / 2, top].map(v => `<path class="grid" d="M34 ${y(v)}H${w - 20}"/><text x="26" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("")}
      <path class="line" d="M${g.map((m, i) => `${x(i)} ${y(m.avg)}`).join("L")}"/>${g.map((m, i) => `<g data-tip="${date(m.date)}: ${num(m.avg)}, ${m.darts} pilar"><circle r="13" fill="transparent" cx="${x(i)}" cy="${y(m.avg)}"/><circle class="dot" r="4.5" cx="${x(i)}" cy="${y(m.avg)}"/></g>`).join("")}
      <text class="strong" x="${x(g.length - 1)}" y="${y(last.avg) - 11}" text-anchor="end">${num(last.avg)}</text><text x="34" y="${h - 4}">${date(g[0].date)}</text><text x="${w - 20}" y="${h - 4}" text-anchor="end">${date(last.date)}</text></svg>`;
  },
  bars(rows) {
    const top = Math.max(1, ...rows.map(r => r[1]));
    return `<div class="p-bars">${rows.map(([name, v, text]) => `<div data-tip="${esc(name)}: ${esc(text)}"><span>${name}</span><i><b style="width:${100 * v / top}%"></b></i><span>${text.replace(/ rundor$/, "")}</span></div>`).join("")}</div>`;
  },

  /* ---------- Träffbild ---------- */
  board(inner, r = this.data.radii, plain) {
    let h = "", nums = "";
    SECTORS.forEach((n, i) => {
      const dark = i % 2 === 0;
      for (const [a, b, c] of [[r[1], r[2], dark ? "#1d1228" : "#3a2c4a"], [r[2], r[3], dark ? "#6b2416" : "#252f8f"], [r[3], r[4], dark ? "#1d1228" : "#3a2c4a"], [r[4], r[5], dark ? "#6b2416" : "#252f8f"]])
        h += `<path d="${wedge(a, b, i * 18)}" fill="${plain ? "none" : c}" stroke="#9a8bae" stroke-opacity=".45" stroke-width=".6"/>`;
      const [x, y] = pt(188, i * 18);
      nums += `<text class="num" x="${x}" y="${y + 1}">${n}</text>`;
    });
    h += `<circle r="${r[1]}" fill="${plain ? "none" : "#252f8f"}" stroke="#9a8bae" stroke-opacity=".45" stroke-width=".6"/><circle r="${r[0]}" fill="${plain ? "none" : "#6b2416"}" stroke="#9a8bae" stroke-opacity=".45" stroke-width=".6"/>`;
    return `<svg class="p-board" viewBox="-205 -205 410 410" role="img" aria-label="Darttavla med ${plain ? "väntad poäng för varje siktpunkt" : "dina träffar"}">${plain ? inner + h : h + inner}${nums}</svg>`;
  },
  traffbild() {
    const d = this.data, s = d.spread, seg = `<div class="seg" role="radiogroup" aria-label="Träffbild"><label><input type="radio" name="p-view" value="alla" ${this.view === "alla" ? "checked" : ""}><span>Alla träffar</span></label><label><input type="radio" name="p-view" value="sikte" ${this.view === "sikte" ? "checked" : ""}><span>Runt siktet</span></label></div>`;
    let plot;
    if (this.view === "alla") plot = this.board(d.points.map(([x, y, f]) => { const k = Math.min(1, 201 / Math.hypot(x, y)); return `<circle class="hit" r="3" cx="${x * k}" cy="${y * k}" data-tip="${label(f)}"/>`; }).join(""));
    else if (!s.cov) plot = this.waiting();
    else {
      const [a, b] = s.axes, lim = Math.max(45, 2.4 * b + Math.hypot(...s.bias)), k = 190 / lim, rings = [20, 40, 60, 80, 100].filter(v => v < lim);
      plot = `<svg class="p-board" viewBox="-205 -205 410 410" role="img" aria-label="Träffar runt siktet, medelpunkt ${s.bias[0]} mm i sidled och ${s.bias[1]} mm i höjd"><path class="grid" d="M-195 0H195M0 -195V195"/>${rings.map(v => `<circle class="grid" r="${v * k}"/><text x="4" y="${-v * k - 4}">${v} mm</text>`).join("")}
        ${s.errors.map(([x, y]) => `<circle class="hit" r="3" cx="${x * k}" cy="${y * k}"/>`).join("")}<g transform="translate(${s.bias[0] * k} ${s.bias[1] * k})"><ellipse class="ring" rx="${b * 1.18 * k}" ry="${a * 1.18 * k}" transform="rotate(${s.tilt})"/><path class="cross" d="M-9 0H9M0 -9V9"/></g></svg>`;
    }
    const dir = (v, a, b) => Math.abs(v) < 1 ? "0 mm" : `${Math.round(Math.abs(v))} mm ${v > 0 ? a : b}`;
    const rows = s.cov ? [["Hälften landar inom", `${Math.round(s.half)} mm`, "från din egen medelpunkt"], ["Medelpunkt i sidled", dir(s.bias[0], "höger", "vänster"), s.sure[0] ? "tydligt drag" : "för litet för att vara säkert"], ["Medelpunkt i höjd", dir(s.bias[1], "lågt", "högt"), s.sure[1] ? "tydligt drag" : "för litet för att vara säkert"],
      ["Spridning i sidled", `±${Math.round(s.sx)} mm`, ""], ["Spridning i höjd", `±${Math.round(s.sy)} mm`, ""], ...(s.group ? [["Mellan två pilar i rundan", `${Math.round(s.group)} mm`, "hur tät gruppen är"]] : [])] : [];
    const t = d.trebles, nth = d.nth.filter(n => n.n);
    return `<div class="p-split"><div>${seg}${plot}${this.view === "sikte" && s.cov ? `<p class="p-dim">Mitten är punkten du siktade på. Hälften av pilarna ligger innanför ringen, och korset är din medelpunkt.</p>` : ""}</div><div>
      ${this.view === "sikte" ? "" : this.waiting()}${rows.length ? `<h3>Precision</h3><table class="p-table">${rows.map(([a, b, c]) => `<tr><th scope="row">${a}</th><td>${b}</td><td class="p-dim">${c}</td></tr>`).join("")}</table>` : ""}
      ${t.n ? `<p>${num(100 * t.hit / t.n)} % träff när du siktar på en trippel (${t.hit} av ${t.n}).</p>` : ""}
      ${nth.length ? `<h3>Poäng per pil i rundan</h3>${this.bars(nth.map((n, i) => [["Första", "Andra", "Tredje"][i], n.avg, num(n.avg)]))}` : ""}
      ${s.known ? `<p class="p-dim">Precisionen räknas på dina siktövningar (${s.n} pilar), där siktet är känt.</p>` : s.cov ? `<p class="p-dim">Kameran ser var pilen sitter men inte var du siktade. Siktet är uppskattat ur läget i matchen och rundans pilar, så siffrorna är ungefärliga.</p>` : ""}</div></div>`;
  },

  /* ---------- Pilens vinkel ---------- */
  teknik() {
    const l = this.data.lean, g = v => `${Math.round(Math.abs(v))}° ${Math.abs(v) < .5 ? "" : v > 0 ? "uppåt" : "nedåt"}`;
    if (l.mid === undefined) return `<p class="p-note">Pilens vinkel visas efter ${l.need} pilar som kameran har läst av. Nu finns ${l.n}.</p>`;
    const line = (v, c, r = 250) => { const a = v * Math.PI / 180; return `<path class="${c}" d="M300 130L${300 - r * Math.cos(a)} ${130 - r * Math.sin(a)}"/>`; };
    const fan = l.last.map(v => line(Math.max(-50, Math.min(50, v)), "lean")).join("");
    const names = ["Tydligt nedåt", "Lite nedåt", "Rakt", "Lite uppåt", "Tydligt uppåt"], nth = l.nth.map((v, i) => [["Första", "Andra", "Tredje"][i], v]).filter(x => x[1] !== null);
    return `<div class="p-split"><div><h3>Så sitter dina pilar, sett från sidan</h3>
      <svg class="p-side" viewBox="0 0 330 260" role="img" aria-label="Pilarnas lutning, i mitten ${g(l.mid)}"><rect x="300" y="8" width="22" height="244" rx="3"/><path class="grid" d="M40 130H300"/>${fan}${line(l.mid, "lean-mid")}<text x="40" y="146">rakt in</text></svg>
      <p class="p-dim">Varje streck är en av de senaste ${l.last.length} pilarna. Det tjocka strecket är din vanliga vinkel.</p></div><div>
      <h3>Fenans läge</h3><table class="p-table"><tr><th scope="row">Vanlig vinkel</th><td>${g(l.mid)}</td></tr><tr><th scope="row">Varierar med</th><td>±${Math.round(l.sd)}°</td></tr>${l.near ? `<tr><th scope="row">Från siktet med din vanliga vinkel</th><td>${Math.round(l.near)} mm</td></tr><tr><th scope="row">Från siktet när vinkeln avviker</th><td>${Math.round(l.far)} mm</td></tr>` : ""}${nth.length === 3 ? nth.map(([n, v]) => `<tr><th scope="row">${n} pilen i rundan</th><td>${g(v)}</td></tr>`).join("") : ""}</table>
      <h3>Hur ofta</h3>${this.bars(l.bins.map((n, i) => [names[i], n, `${Math.round(100 * n / l.n)} %`]))}
      <p class="p-dim">Vinkeln räknas ut från kamerans läge och har några graders osäkerhet. Den mäts när pilen sitter i tavlan, så en pil som träffats av en annan kan ha vridits. Lutning i sidled går inte att mäta säkert med en kamera.</p></div></div>`;
  },

  /* ---------- Strategi ---------- */
  strategi() {
    const d = this.data, s = d.strategy;
    if (!s) return this.waiting();
    const v = s.heat.map(h => h[2]), lo = Math.min(...v), hi = Math.max(...v), best = s.heat[v.indexOf(hi)];
    const shade = t => `color-mix(in oklab, #ffc531 ${Math.round(100 * t)}%, #231546)`;
    const map = this.board(s.heat.map(([x, y, p]) => `<rect x="${x - 3}" y="${y - 3}" width="6.3" height="6.3" fill="${shade((p - lo) / (hi - lo))}" data-tip="${num(3 * p)} poäng per runda"/>`).join(""), d.radii, true).replace("</svg>", `<circle class="aim-out" r="9" cx="${best[0]}" cy="${best[1]}"/><circle class="aim-in" r="9" cx="${best[0]}" cy="${best[1]}"/></svg>`);
    const tries = Object.fromEntries(d.tries.map(t => [t.field, t]));
    const score = Object.entries(s.score).sort((a, b) => b[1] - a[1]);
    return `<div class="p-split"><div><h3>Väntad poäng beroende på var du siktar</h3>${map}<p class="p-dim">Ljusare ger mer. Ringen visar bästa punkten: ${num(3 * hi)} poäng per runda.</p></div><div>
      <h3>Vad du bör sikta på när det är långt kvar</h3>${this.bars(score.map(([f, p]) => [label(f), p, `${num(3 * p)} per runda`]))}
      <h3>Din väg ut</h3><label class="p-left">Kvar <input id="p-left" type="number" min="2" max="170" value="${this.left}"></label><p id="p-route" role="status">${this.route()}</p>
      <h3>${s.double_out ? "Bra att lämna" : "Bra att lämna, rakt avslut"}</h3><table class="p-table"><tr><th>Kvar</th><th>Sikta på</th><th>Rundor för att gå ut</th></tr>${s.leaves.slice(0, 5).map(l => `<tr><td>${l.left}</td><td>${label(l.aim)}</td><td>${num(l.turns)}</td></tr>`).join("")}</table>
      <h3>Dubblarna</h3><table class="p-table"><tr><th>Fält</th><th>Väntad träff</th><th>I match</th></tr>${s.doubles.filter(x => tries[x.field] || ["D20", "D16", "D12", "D10", "D8", "D18", "BULL"].includes(x.field)).slice(0, 10).map(x => `<tr><td>${label(x.field)}</td><td>${num(100 * x.chance)} %</td><td>${tries[x.field] ? `${tries[x.field].hit} av ${tries[x.field].n}` : "–"}</td></tr>`).join("")}</table>
      <p class="p-dim">Råden räknas på din spridning och ditt drag just nu${d.spread.n < 150 ? `. De bygger på ${d.spread.n} pilar och blir säkrare när du kastat fler` : ""}.</p></div></div>`;
  },
  route() {
    const r = this.data.strategy.routes[this.left];
    if (!r) return "Skriv ett tal mellan 2 och 170.";
    const usual = r.usual ? `Vanliga vägen är ${r.usual.map(f => f === "BULL" ? "bull" : short(f)).join(", ")}.` : "Går inte att ta på tre pilar.";
    return `<b>${label(r.aim)}</b> är ditt bästa sikte med första pilen. Du behöver i snitt ${num(r.turns)} rundor. ${usual}`;
  },

  /* ---------- Matcher ---------- */
  matcher() {
    const g = this.data.games;
    const dr = this.data.drills;
    const drills = dr.length ? `<h3>Siktövningar</h3><table class="p-table wide"><tr><th>Datum</th><th>Sikte</th><th>Träff</th><th>Rätt siffra</th><th>Hälften inom</th><th>Drag i sidled</th><th>Drag i höjd</th></tr>${dr.map(d => `<tr><td>${date(d.date)}</td><td>${label(d.target)}</td><td>${d.hit} av ${d.n}</td><td>${d.same} av ${d.n}</td><td>${d.half === null ? "–" : Math.round(d.half) + " mm"}</td><td>${Drill.side(d.bias)}</td><td>${Drill.height(d.bias)}</td></tr>`).join("")}</table>` : "";
    return drills + (g.length ? `<h3>Matcher</h3><table class="p-table wide"><tr><th>Datum</th><th>Mot</th><th>Spel</th><th>Resultat</th><th>Leg</th><th>Snitt</th><th>Högsta runda</th><th>Pilar</th></tr>${g.map(m => `<tr><td>${date(m.date)}</td><td>${esc(m.against.join(", ")) || "ensam"}</td><td>${m.start}</td><td>${!m.done ? "Ej avslutad" : m.won ? "Vinst" : "Förlust"}</td><td>${m.legs} av ${m.of}</td><td>${num(m.avg)}</td><td>${m.best}</td><td>${m.darts}</td></tr>`).join("")}</table>` : drills ? "" : `<p class="p-empty">Inga matcher än.</p>`);
  },
};
const num = v => v === null || v === undefined ? "–" : (Math.round(v * 10) / 10).toFixed(1).replace(".", ",");
const date = d => new Date(d).toLocaleDateString("sv-SE", { day: "numeric", month: "short" });

$("known").addEventListener("click", e => {
  const n = e.target.closest("[data-player]")?.dataset.player;
  if (!n) return;
  const free = names.findIndex(x => !x.trim());
  if (free >= 0) names[free] = n; else if (names.length < 8) names.push(n);
  drawNames();
});
$("p-new").onsubmit = async e => {
  e.preventDefault();
  const input = e.target.querySelector("input"), name = input.value.trim().replace(/\s+/g, " ");
  if (!name || !await post("/profile-new", { name })) return;
  input.value = "";
  await Profile.load();
  Profile.name = Profile.list.find(p => p.name.toLowerCase() === name.toLowerCase())?.name ?? Profile.name;
  await Profile.show();
};
$("profile").addEventListener("change", e => {
  const { name, value } = e.target;
  if (name === "p-who") { Profile.name = value; Profile.show(); }
  if (name === "p-tab") { Profile.tab = value; Profile.draw(); $("p-body").scrollTop = 0; $("p-tabs").querySelector(":checked").focus(); }
  if (name === "p-view") { Profile.view = value; Profile.draw(); $("p-body").querySelector("[name=p-view]:checked").focus(); }
});
$("profile").addEventListener("input", e => {
  if (e.target.id === "p-left") { Profile.left = +e.target.value; $("p-route").innerHTML = Profile.route(); }
});
$("profile").addEventListener("pointermove", e => Profile.tip(e.target.closest("[data-tip]")?.dataset.tip, e.clientX, e.clientY));
$("profile").addEventListener("pointerleave", () => Profile.tip());
$("profile").addEventListener("click", async e => {
  const a = e.target.dataset.p;
  if (a === "reset" || a === "delete") {
    $("p-remove").innerHTML = `<span>${a === "reset" ? `Nollställa all statistik för ${esc(Profile.name)}? Namnet finns kvar, men matcher och siktövningar försvinner.` : `Ta bort ${esc(Profile.name)} och all statistik?`} Det går inte att ångra.</span><button class="next" data-p="${a}-yes">${a === "reset" ? "Nollställ" : "Ta bort kontot"}</button><button class="quiet" data-p="no">Behåll</button>`;
    $("p-remove").querySelector("[data-p=no]").focus();
  }
  if (a === "no") Profile.draw();
  if (a === "reset-yes" || a === "delete-yes") {
    const reset = a === "reset-yes";
    if (await post(reset ? "/profile-reset" : "/profile-delete", { name: Profile.name })) { if (!reset) Profile.name = null; await Profile.open(); }
    else $("p-remove").innerHTML = `<span>${esc(Profile.name)} spelar just nu. Avsluta matchen eller övningen först.</span>`;
  }
});
$("profile").addEventListener("close", () => { if (!state?.match) Profile.chips(); });
