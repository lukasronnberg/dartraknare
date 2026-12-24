"use strict";
/* Scenljud: pilar, repriser och allt som händer i spellägena. Spelas exakt i takt med animationerna.
   Filerna byggs av verktyg/bygg_scenljud.py, se scenljud/KALLOR.md. */
const Stage = {
  names: {}, last: {}, live: new Set(), seen: null,
  async load() {
    try { this.names = await (await fetch("/scenljud")).json(); } catch { return; }
    for (const k of Object.values(this.names).flat().sort((a, b) => b.startsWith("ui_") - a.startsWith("ui_"))) await Sound.buffer(k).catch(() => {}); // färdiga innan de behövs
  },
  /* name kan ha varianter (claim -> claim_1..3). Samma kommer aldrig två gånger i rad. at = sekunder från nu */
  play(name, { gain = 1, at = 0, rate = 1, vary = .04, pan = 0, group = "spel" } = {}) {
    if (!Sound.ctx || !Sound.on) return;
    const all = this.names[name] ?? (Object.values(this.names).some(v => v.includes(name)) ? [name] : []); // exakt fil går också bra
    if (!all.length) return;
    const fresh = all.length > 1 ? all.filter(k => k !== this.last[name]) : all;
    const key = this.last[name] = fresh[Math.random() * fresh.length | 0], start = Sound.ctx.currentTime + at;
    const a = { group, start };
    this.live.add(a);
    Sound.buffer(key).then(b => {
      if (!this.live.has(a)) return;
      const c = Sound.ctx, late = c.currentTime - start;
      if (late > .25) return this.live.delete(a); // hellre tyst än i otakt
      a.s = c.createBufferSource(); a.g = c.createGain();
      a.s.buffer = b; a.s.playbackRate.value = rate * (1 + (Math.random() - .5) * 2 * vary);
      a.g.gain.value = gain;
      const p = c.createStereoPanner();
      p.pan.value = pan;
      a.s.connect(a.g).connect(p).connect(Sound.master);
      a.s.start(Math.max(c.currentTime, start), Math.max(0, late));
      a.s.onended = () => this.live.delete(a);
    }).catch(() => this.live.delete(a));
  },
  stop(group) { // tonar ut det som låter och glömmer det som väntar
    for (const a of [...this.live]) {
      if (group ? a.group !== group : a.group === "knapp") continue; // en ångring ska inte klippa knappens eget ljud
      this.live.delete(a);
      if (!a.s) continue;
      a.g.gain.setTargetAtTime(0, Sound.ctx.currentTime, .04);
      a.s.stop(Sound.ctx.currentTime + .25);
    }
  },
  dart(f, at = 0) {
    const pan = typeof centre === "function" && f !== "MISS" ? Math.max(-.4, Math.min(.4, centre(f)[0] / 300)) : 0;
    if (f === "MISS") return this.play("wall", { gain: .9, at });
    this.play("board", { pan, vary: .05, at });
    const accent = f === "BULL" || f === "25" ? "acc_bull" : { D: "acc_double", T: "acc_treble" }[f[0]];
    if (accent) this.play(accent, { gain: f === "25" ? .5 : .85, at: at + .05, vary: 0, pan });
  },

  /* ---- Knappar: ett ljud per sorts val, så att det känns i handen ---- */
  press(e) {
    if (e.type === "change") return e.target.matches("select, input[type=radio], input[type=checkbox]") && this.ui("pick");
    const b = e.target.closest?.("button");
    if (!b || b.disabled || /^(play|rec)$/.test(b.dataset.a ?? "")) return; // de spelar upp något själva
    this.ui(b.matches(".go") ? "start" : b.matches(".next") ? "go" : "close" in b.dataset || /cancel/.test(b.id + b.dataset.d) ? "back" : b.dataset.open || b.id === "end" ? "open" : "tap");
  },
  ui(kind) { this.play(`ui_${kind}`, { group: "knapp", gain: .8, vary: kind === "tap" || kind === "pick" ? .03 : 0 }); },

  /* ---- Repriser: anropas från repris.js ---- */
  replay(cue, v = {}) {
    const o = { group: "repris" };
    Sound.rerun?.(cue, v); // publiken
    if (cue === "in") this.play("wipe", o);
    if (cue === "next") this.play("wipe", { ...o, gain: .8 });
    if (cue === "throw") { // svischet växer och slutar precis i nedslaget
      const long = v.seconds > 1.4, size = long ? 1.736 : 1.116, rate = size / v.seconds;
      this.play(long ? "fly_long" : "fly_mid", { ...o, rate, vary: 0, gain: .9 });
      this.play(v.final ? "slam_win" : "slam", { ...o, at: v.seconds - .008, vary: v.final ? 0 : .03, rate: 1 + .04 * (v.index ?? 0) });
      if (/^[DT]|BULL/.test(v.field ?? "")) this.play("sign", { ...o, at: v.seconds + .12, vary: 0, rate: [1, 1.1225, 1.3348][v.index ?? 0] });
    }
    if (cue === "clip") this.play("wipe_out", o);
    if (cue === "clipHit") this.play("slam", { ...o, gain: .8 });
    if (cue === "out") this.play("wipe_out", { ...o, gain: .8 });
    if (cue === "stop") this.stop("repris");
  },

  /* ---- Spellägen: jämför ställningen före och efter ---- */
  watch(m) { // före och efter senaste ritningen
    const key = m?.mode ? JSON.stringify([m.mode, m.board]) : "";
    if (key === this.seen?.key) return null;
    const was = this.seen;
    this.seen = { key, mode: m?.mode, board: m?.board };
    return was && was.mode === m?.mode ? was.board : null;
  },
  party(m, was, effect = "") {
    if (!m?.mode || !Sound.ctx) return;
    if (/^Ras/.test(effect)) return this.play("collapse", { vary: 0 });
    if (!was) return;
    const b = m.board, cue = this.cues[m.mode], n = b.players?.length ?? 0;
    for (let i = 0; i < n; i++) if (b.players[i].out && !was.players[i]?.out) this.play("out", { at: .9, vary: 0 });
    cue?.(this, b, was, m);
  },
  cues: {
    erovra(S, b, was) {
      const kinds = new Set(b.last.map(x => x.kind)), field = b.last.at(-1)?.field;
      if (kinds.has("bomb")) return S.play("bomb", { vary: 0 });
      if (kinds.has("steal")) { S.play("steal"); S.play("claim", { at: .22 }); }
      else if (kinds.has("claim")) S.play("claim");
      else if (kinds.has("damage")) S.play("damage");
      else if (kinds.has("defend")) S.play(`shield_${Math.max(1, Math.min(3, b.shield[field] ?? 1))}`, { at: .05, vary: .02 });
    },
    trerad(S, b, was) {
      if (b.last !== null && b.cells[b.last]?.team !== was.cells[b.last]?.team && b.cells[b.last]?.team !== null) {
        S.play("chalk", { at: .2 });
        if (b.cells[b.last].team === 0) S.play("chalk", { at: .42 }); // krysset har två streck
        S.play("mark", { at: .5, vary: 0 });
      }
      if (b.line && !was.line) S.play("line", { at: .75, vary: 0 });
    },
    derby(S, b, was) {
      b.players.forEach((p, i) => {
        const d = p.pos - was.players[i].pos;
        if (d > 0) S.play(`gallop_${Math.min(3, d)}`, { vary: .02 });
        if (d < 0) S.play("shoved");
      });
    },
    tornet(S, b, was) {
      b.players.forEach((p, i) => {
        const d = was.players[i].left - p.left;
        if (d > 0) S.play(`bricks_${d > 38 ? 3 : d > 15 ? 2 : 1}`);
        if (d > 0 && !p.left) S.play("collapse", { at: .25, vary: 0 }); // sista stenen: hela tornet är nere
      });
    },
    ormar(S, b, was) {
      b.players.forEach((p, i) => {
        if (p.pos === was.players[i].pos || !(p.path?.length > 1) || p.path[0] !== was.players[i].pos) return;
        let at = 0;
        for (let k = 1; k < p.path.length; k++) { // samma tider som travel() i partybanor.js
          const [a, z] = [p.path[k - 1], p.path[k]];
          if (+b.jumps[a] === z) {
            S.play(z > a ? "ladder" : "snake", { at: at + .22, vary: 0 });
            at += .22 + (z > a ? .72 : .8);
          } else for (let s = a; s !== z; s += Math.sign(z - s)) {
            at += .18;
            S.play("hop", { at: at - .03, vary: 0, rate: 2 ** ([0, 2, 4, 7, 9, 12][Math.abs(s - a) % 6] / 12) });
          }
        }
      });
    },
    limbo(S, b, was, m) {
      const lost = b.players.some((p, i) => p.lives < was.players[i].lives);
      if (lost) return S.play("rod_fall", { vary: .02 });
      if (b.last === "pass" && (m.full ?? m.turn.length >= 3) && b.bar !== was.bar) return S.play("under", { vary: 0 });
      if (b.sum > was.sum) S.play("creak", { gain: .9 });
    },
    cricket(S, b, was) {
      let k = 0;
      b.players.forEach((p, i) => {
        for (const n of b.numbers) for (let v = was.players[i].marks[n] ?? 0; v < Math.min(3, p.marks[n] ?? 0); v++) S.play("chalk", { at: .09 * k++ });
      });
      if (b.closed.length > was.closed.length) S.play("closed", { at: .3, vary: 0 });
    },
    clock(S, b, was) {
      b.players.forEach((p, i) => { if (p.pos > was.players[i].pos) S.play("hop", { vary: 0, rate: 2 ** ([0, 2, 4, 7, 9][p.pos % 5] / 12 + (p.pos > 10 ? 1 : 0)) }); });
    },
    killer(S, b, was) {
      let k = 0;
      b.players.forEach((p, i) => {
        for (let v = p.lives; v < was.players[i].lives; v++) S.play("glass", { at: .16 * k++ });
        if (p.killer && !was.players[i].killer) S.play("blade", { at: .1, vary: 0 });
      });
    },
  },
};
for (const type of ["click", "change"]) document.addEventListener(type, e => Stage.press(e), true);
