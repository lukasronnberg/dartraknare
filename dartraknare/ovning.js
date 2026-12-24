"use strict";
/* Siktövning: samma fält varje gång, så att siktet är känt. */
const Drill = {
  target: "T20", count: 30, key_: "",
  TARGETS: ["T20", "T19", "T18", "BULL", "D20", "D16", "D10", "D8"],
  side: b => !b ? "–" : Math.abs(b[0]) < 1 ? "0 mm" : `${Math.round(Math.abs(b[0]))} mm ${b[0] > 0 ? "höger" : "vänster"}`,
  height: b => !b ? "–" : Math.abs(b[1]) < 1 ? "0 mm" : `${Math.round(Math.abs(b[1]))} mm ${b[1] > 0 ? "lågt" : "högt"}`,

  async open() {
    await Profile.load();
    const seg = (group, items, now) => items.map(([v, t]) => `<label><input type="radio" name="${group}" value="${esc(v)}" ${String(v) === String(now) ? "checked" : ""}><span>${esc(t)}</span></label>`).join("");
    const known = Profile.list.map(p => [p.name, p.name]);
    $("drill-who").innerHTML = seg("d-who", known, known.some(k => k[0] === Profile.name) ? Profile.name : known[0]?.[0]);
    $("drill-who").hidden = !known.length;
    $("drill-target").innerHTML = seg("d-target", this.TARGETS.map(t => [t, label(t)]), this.target);
    $("drill-count").innerHTML = seg("d-count", [15, 30, 60].map(n => [n, n]), this.count);
    $("drill-error").textContent = "";
  },
  /* Tavlan är samma element i match och övning. */
  place(on) {
    const home = on ? $("d-board") : document.querySelector("#game .board-wrap");
    if ($("board").parentNode !== home) { home.append($("board"), $("flight")); Flight.clear(); }
    if (!on) this.key_ = "";
  },
  render(d) {
    Flight.sync(d.turn, 0);
    drawPins(d.turn); drawAim(d.done ? null : [d.target]);
    if (picked && !d.turn.some(x => x.id === picked)) picked = null;
    const key = JSON.stringify([d.id, d.n, d.hit, d.turn, picked, d.done, offline, state.camera.live, state.camera.ready]);
    if (key === this.key_) return;
    this.key_ = key;
    $("d-who").textContent = d.name;
    $("d-count").textContent = d.done ? "Klar" : `Pil ${d.n + 1} av ${d.count}`;
    $("d-target").textContent = d.done ? `${label(d.target)}, klart!` : label(d.target);
    $("d-hit").textContent = d.hit;
    $("d-same").innerHTML = `träffar på ${d.n} ${d.n === 1 ? "pil" : "pilar"}${d.target === "BULL" ? `<br>${d.same} i bull eller 25` : `<br>${d.same} i rätt siffra`}`;
    const same = d.before.filter(b => b.half !== null), last = same.at(-1);
    const rows = [["Hälften landar inom", d.half === null ? null : `${Math.round(d.half)} mm`, last && `${Math.round(last.half)} mm`], ["Drag i sidled", d.bias && this.side(d.bias), last && this.side(last.bias)], ["Drag i höjd", d.bias && this.height(d.bias), last && this.height(last.bias)]];
    $("d-facts").innerHTML = d.bias ? `<table class="p-table"><tr><th></th><th>Nu</th>${last ? "<th>Förra gången</th>" : ""}</tr>${rows.map(([a, b, c]) => `<tr><th scope="row">${a}</th><td>${b}</td>${last ? `<td>${c}</td>` : ""}</tr>`).join("")}</table>`
      : `<p class="p-dim">Spridning och drag visas efter sex avlästa pilar.</p>`;
    $("d-darts").innerHTML = [0, 1, 2].map(i => {
      const x = d.turn[i];
      return x ? `<button class="dart hit ${x.field === d.target ? "T" : ""} ${picked === x.id ? "sel" : ""}" data-id="${esc(x.id)}" aria-label="Pil ${i + 1}: ${label(x.field)}. Rätta."><b>${short(x.field)}</b></button>` : `<div class="dart"></div>`;
    }).join("");
    const cam = state.camera;
    $("d-hint").textContent = offline ? "Ingen kontakt med programmet. Starta spelet igen i Terminal." : picked ? "Klicka på fältet där pilen sitter." : d.done ? ""
      : !cam.live ? "Klicka på tavlan där pilen sitter. Utan kamera mäts bara träffar." : !cam.ready ? "Töm tavlan så att kameran kan kalibreras." : d.turn.length === 3 ? "Plocka ut pilarna och fortsätt." : "";
    $("d-buttons").innerHTML = picked ? `<button class="quiet" data-d="MISS">Miss</button><button class="quiet" data-d="FALSE">Ta bort pilen</button><button class="quiet" data-d="cancel">Avbryt</button>`
      : `<button class="quiet" data-d="undo" ${d.n ? "" : "disabled"}>Ångra</button>${d.done ? `<button class="quiet" data-d="stats">Se statistik</button><button class="next" data-d="again">En gång till</button>` : ""}`;
  },
  react(e) {
    const f = e.field;
    const late = flown.size && !calm.matches ? Flight.SNAP / 1000 - .02 : 0;
    Stage.dart(f, late);
    Sound.react(e.done ? "cheer" : e.hit ? "nice_big" : f === "MISS" ? "oh" : "hum", late, 1, e.hit ? e.row : 0);
    document.querySelectorAll(`#board [data-f="${f}"]`).forEach(p => { if (f !== "MISS") { p.classList.remove("hot"); void p.getBoundingClientRect(); p.classList.add("hot"); } });
  },
  key(e) {
    if (document.querySelector("dialog[open]") || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "Backspace") undo();
    else if ("123".includes(e.key) && state.drill.turn[e.key - 1]) { picked = state.drill.turn[e.key - 1].id; render(); }
    else if (e.key === "Escape") { picked = null; render(); }
  },
};
$("d-darts").addEventListener("click", e => {
  const id = e.target.closest(".hit")?.dataset.id;
  if (id) { picked = picked === id ? null : id; render(); }
});
$("d-buttons").addEventListener("click", e => {
  const a = e.target.dataset.d;
  if (a === "undo") undo();
  if (a === "cancel") { picked = null; render(); }
  if (a === "MISS" || a === "FALSE") choose(a);
  if (a === "again") post("/drill-again").then(poll);
  if (a === "stats") { Profile.tab = "traffbild"; Profile.view = "sikte"; $("profile").showModal(); Profile.open(state.drill.name); }
});
$("d-end").onclick = () => post("/drill-end").then(poll);
$("drill-form").onsubmit = async e => {
  e.preventDefault();
  const f = new FormData(e.target), name = $("drill-name").value.trim() || f.get("d-who");
  if (!name) { $("drill-error").textContent = "Skriv ett namn först."; $("drill-name").focus(); return; }
  Drill.target = f.get("d-target"); Drill.count = +f.get("d-count");
  await Sound.init();
  if (!await post("/drill", { name, target: Drill.target, count: Drill.count })) { $("drill-error").textContent = "Övningen gick inte att starta. Avsluta matchen först."; return; }
  $("drill-name").value = "";
  Profile.name = name;
  $("drill-new").close();
  poll();
};
