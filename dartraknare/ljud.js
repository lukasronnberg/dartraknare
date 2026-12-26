"use strict";
/* ---------- Ljud ---------- */
const Sound = {
  ctx: null, on: localStorage.ljud !== "av", calls: {}, buffers: new Map(), queue: [], talking: false,
  init() { return this.ready ??= this.setup().finally(() => { if (this.ctx?.state !== "running") this.ready = null; }); },
  async setup() {
    if (!this.ctx) {
      // Lite större buffert, annars sprakar det när datorn samtidigt analyserar kamerabilden
      this.ctx = new AudioContext({ latencyHint: .06 });
      this.master = this.ctx.createGain();
      this.crowd = this.ctx.createGain();
      this.scene = this.ctx.createGain(); // publik och musik
      this.scene.connect(this.master);
      this.crowd.connect(this.scene);
      // Allt i salen delar samma rum, annars låter ljuden inklippta
      this.hall = this.ctx.createConvolver();
      this.hall.buffer = this.room();
      const wet = this.ctx.createGain();
      wet.gain.value = .3;
      this.crowd.connect(this.hall).connect(wet).connect(this.scene);
      const limiter = this.ctx.createDynamicsCompressor();
      // Inget får gå över maxnivån. Begränsaren höjer själv nivån lite, så trim lämnar marginal efteråt
      limiter.threshold.value = -6; limiter.knee.value = 3; limiter.ratio.value = 20;
      limiter.attack.value = .002; limiter.release.value = .25;
      this.trim = this.ctx.createGain(); this.trim.gain.value = .8;
      this.master.connect(limiter).connect(this.trim).connect(this.ctx.destination);
      this.master.gain.value = this.on ? 1 : 0;
      this.music = this.ctx.createGain();
      this.tunes = this.ctx.createGain(); this.tunesBack = this.ctx.createGain(); // all musik, sänks under repriser
      this.music.connect(this.tunes).connect(this.scene);
      // Bakgrundsmusiken låter som om den kommer från högtalare längre bort i lokalen
      this.muffle = this.ctx.createBiquadFilter();
      this.muffle.type = "lowpass"; this.muffle.frequency.value = DULL; this.muffle.Q.value = .5;
      this.back = this.ctx.createGain(); this.back.gain.value = 0;
      this.muffle.connect(this.back).connect(this.tunesBack).connect(this.scene);
      this.tunesBack.connect(this.hall);
      const far = this.ctx.createGain(); far.gain.value = .3; // låtarna spelas också i salen
      this.tunes.connect(far).connect(this.hall);
      await this.reload();
      if (typeof Stage !== "undefined") Stage.load(); // före publiken: pilen måste låta direkt
      this.startBeds();
    }
    if (this.ctx.state === "suspended") await this.ctx.resume();
  },
  room() {
    const r = this.ctx.sampleRate, n = r * 1.7 | 0, b = this.ctx.createBuffer(2, n, r);
    for (let c = 0; c < 2; c++) {
      const x = b.getChannelData(c);
      let y = 0;
      for (let i = r * .018 | 0; i < n; i++) {
        const t = i / r, dull = .5 - .35 * Math.min(1, t); // svansen blir mörkare och mörkare
        y += dull * ((Math.random() * 2 - 1) * Math.exp(-4.2 * t) - y);
        x[i] = y;
      }
    }
    return b;
  },
  async reload() {
    for (const [name, path] of [["calls", "/calls"], ["crowds", "/crowd"], ["songs", "/music"]])
      try { const r = await fetch(path); if (r.ok) this[name] = await r.json(); } catch {}
  },
  async buffer(key) {
    const id = `${key}?${this.calls[key]?.v ?? 0}`;
    if (!this.buffers.has(id)) {
      this.buffers.set(id, fetch(`/sound/${id}`).then(r => r.ok ? r.arrayBuffer() : Promise.reject()).then(b => this.ctx.decodeAudioData(b)));
      this.buffers.get(id).catch(() => this.buffers.delete(id));
    }
    return this.buffers.get(id);
  },
  async play(key, { gain = 1, to = this.master, delay = 0 } = {}) {
    if (!this.ctx || !this.on) return null;
    try {
      const b = await this.buffer(key), s = this.ctx.createBufferSource(), g = this.ctx.createGain();
      s.buffer = b; g.gain.value = gain;
      s.connect(g).connect(to);
      s.start(this.ctx.currentTime + delay);
      return new Promise(done => { s.onended = done; });
    } catch { return null; }
  },
  say(key, wait = 0) {
    if (!this.ctx || !this.on) return;
    this.queue.push({ key, wait, at: Date.now() });
    this.talk();
  },
  async talk() {
    if (this.talking) return;
    this.talking = true;
    while (this.queue.length) {
      const { key, wait, at } = this.queue.shift();
      if (Date.now() - at > 9000) continue;
      if (wait) await new Promise(r => setTimeout(r, wait));
      this.crowd.gain.setTargetAtTime(.62, this.ctx.currentTime, .08);
      this.music.gain.setTargetAtTime(.4, this.ctx.currentTime, .1);
      await this.play(key, { gain: 1.1 });
      this.crowd.gain.setTargetAtTime(1, this.ctx.currentTime, .35);
      this.music.gain.setTargetAtTime(1, this.ctx.currentTime, .5);
    }
    this.talking = false;
  },
  /* Publiken: sorl i botten, ett "ooooh" som växer före viktiga pilar och reaktioner i flera lager ovanpå. */
  crowds: {}, songs: { songs: [] }, beds: {}, active: [], last: {}, energy: 0, energyAt: 0,
  async startBeds() {
    const loops = ["murmur", "murmur_high", "murmur_tense", "a_bed"];
    await Promise.all(loops.map(async name => {
      try {
        const s = this.ctx.createBufferSource(), g = this.ctx.createGain();
        s.buffer = await this.buffer(name); s.loop = true;
        g.gain.value = 0;
        s.connect(g);
        g.connect(this.crowd); s.start(0, Math.random() * s.buffer.duration);
        this.beds[name] = { g, s, at: 0 };
      } catch {}
    }));
    this.mood();
    // Läs in resten i förväg, så att reaktionerna kommer direkt
    for (const key of Object.values(this.crowds).flat()) await this.buffer(key).catch(() => {});
  },
  heat() { return this.energy * Math.exp(-(performance.now() - this.energyAt) / 15000); },
  excite(v) { this.energy = Math.min(1, Math.max(v, this.heat() + v * .3)); this.energyAt = performance.now(); },
  bed(name, value, time) {
    const b = this.beds[name];
    if (!b || Math.abs(b.at - value) < .015) return;
    b.at = value;
    b.g.gain.setTargetAtTime(value, this.ctx.currentTime, time);
  },
  /* Vad publiken gör mellan pilarna. Körs flera gånger i sekunden. */
  readyAt: 0, throwKey: "", aim: null, busyUntil: 0, drift: 1,
  mood() {
    if (!this.ctx) return;
    const m = state?.match, now = performance.now(), t = m?.tension ?? 0, hot = this.heat(), live = m && !m.finished;
    const key = m ? `${m.current}/${m.leg}/${m.set}/${m.turn.length}/${m.full}` : "";
    if (key !== this.throwKey) { this.throwKey = key; this.readyAt = now + (m?.turn.length ? 450 : 2200); }
    if (now > (this.driftAt ?? 0)) { this.drift = .65 + Math.random() * .7; this.driftAt = now + 2000 + Math.random() * 3500; }
    // Publiken tystnar när spelaren siktar på något viktigt och pratar mest när pilarna plockas ut
    const quiet = this.song ? .35 : 1, between = !m || m.full || !m.turn.length ? 1.15 : .9, hold = 1 - .72 * Math.max(t, (m?.swell ?? 0) * .7);
    // Ett sus går genom salen efter varje pil, och det lägger sig när nästa kast är på väg
    const since = now - (this.hitAt ?? -1e5), breath = since < 1300 ? 1.5 : m?.turn.length && !m.full ? .75 : 1;
    const calm = hold * between * this.drift * breath * quiet;
    this.bed("murmur", m ? 1.05 * calm * (1 - .4 * hot) : state && !state.drill && !state.training ? .3 * this.drift : 0, since < 1300 ? .15 : t > .5 ? .4 : .8);
    this.bed("murmur_high", m ? hot * .6 * calm : 0, 1.2);
    this.bed("murmur_tense", m ? Math.min(1, t * 1.2) * quiet : 0, .6);
    this.bed("a_bed", m ? (.22 + .5 * hot) * calm : 0, t > .5 ? .5 : 1.4);
    this.expect(live && !m.full && !this.song ? m.swell : 0, now);
    if (live && !this.song && !this.aim && now > (this.shoutAt ??= now + 4000)) {
      const r = Math.random();
      if (now > this.busyUntil) {
        if (r < .4) this.layer("lone", (.35 + .4 * Math.random()) * (1 + .5 * hot));
        else if (r < .65 && t < .5) this.layer("whoop", .25 + .3 * hot);
        else if (r < .8 && t < .5) this.layer("laugh", .3);
      }
      this.shoutAt = now + (6000 + Math.random() * 12000) * (1 - .4 * hot);
    }
    if (this.chanting && this.aim) this.fade(this.chanting, .9);
    this.background(live, now);
  },
  /* "Ooooh" medan spelaren siktar: en hel våg i taget, som tonar ut av sig själv om kastet dröjer */
  expect(level, now) {
    if (level < .1) { if (this.aim) this.release(.5); return; }
    if (this.aim || now < this.readyAt) return;
    const mine = this.aim = {};
    this.layer("aim", (.35 + .85 * level) * (this.again ? .7 : 1)).then(a => {
      if (!a) { if (this.aim === mine) this.aim = null; return; }
      if (this.aim !== mine) return this.fade(a, .1);
      mine.a = a;
      a.s.addEventListener("ended", () => {
        if (this.aim !== mine) return;
        this.aim = null; this.again = true;
        this.readyAt = performance.now() + 2500 + Math.random() * 3000; // hämta andan
      });
    });
  },
  release(time) {
    const mine = this.aim;
    this.aim = null;
    if (mine?.a) this.fade(mine.a, time);
  },
  impact() { // pilen syns i tavlan men är inte avläst: publiken lutar sig framåt
    const g = this.aim?.a?.g.gain;
    if (g) g.setTargetAtTime(g.value * 1.25, this.ctx.currentTime, .08);
  },
  cutSwell() { // utfallet är klart: "ooooh" går över i reaktionen
    this.release(.22); this.again = false; this.hitAt = performance.now();
    this.readyAt = performance.now() + 450;
  },
  /* ---- Repriser: publiken ser dem på storbildsskärmen och lever med en gång till ---- */
  rerun(cue, v = {}) {
    if (!this.ctx || !this.on) return;
    const music = (level, time) => [this.tunes, this.tunesBack].forEach(g => g.gain.setTargetAtTime(level, this.ctx.currentTime, time));
    const land = time => { // "ooooh" släpper
      clearTimeout(this.rerunTimer);
      const mine = this.rerunAim;
      this.rerunAim = null;
      if (mine?.a) this.fade(mine.a, time);
    };
    const rise = (gain, seconds) => { // "ooooh" växer med pilens flykt och är som starkast i nedslaget
      land(.15);
      const mine = this.rerunAim = {};
      this.layer("aim", gain, 0, seconds * .9).then(a => { if (!a) return; if (this.rerunAim === mine) mine.a = a; else this.fade(a, .1); });
    };
    if (cue === "in") { this.release(.3); music(.3, .15); }
    if (cue === "throw") {
      const last = v.final || v.last, good = /^[DT]|BULL/.test(v.field ?? "");
      rise(v.final ? 1.5 : [.75, 1, 1.35][v.index] ?? 1.35, v.seconds);
      const what = v.final ? "win_leg" : v.field === "MISS" ? "groan" : last ? good ? "roar" : "cheer" : good ? v.index ? "build_big" : "nice_big" : "nice";
      this.rerunTimer = setTimeout(() => { land(.2); this.react(what, 0, v.final || last ? 1 : 1.15); }, v.seconds * 1000);
    }
    if (cue === "clip") rise(.9, .8);
    if (cue === "clipHit") { land(.2); this.react("cheer_big", 0, .9); }
    if (cue === "out") { land(.3); this.react("clap", .15, .8); music(1, .5); }
    if (cue === "stop") { land(.15); music(1, .3); }
  },
  /* ---- Bakgrundsmusik ---- */
  level: +(localStorage.bakgrund ?? 50),
  async background(live, now) {
    const menu = !!state && !state.match && !state.drill && !state.training && !document.hidden;
    const want = (live || menu) && this.on && this.musicOn && this.level > 0;
    if (!want || this.song) {
      if (this.bg) this.stopBackground(want ? .5 : 1.5);
      this.bgAt = now + 1500;
      return;
    }
    // Dovare när det är spänt, friare direkt efter en stor runda
    const m = state.match, lift = m && now < (this.liftUntil ?? 0), tense = m ? Math.max(m.tension, m.swell * .8) : 0;
    let volume = this.level / 50 * (lift ? 2.6 : now < this.busyUntil ? .5 : 1 - .75 * tense);
    // Zombienatten har egen musik: tydligare, starkare ju närmare de är och lugnare mellan rundorna
    const night = m?.mode === "zombie" ? (m.board.rest ? "andrum" : "zombie") : "", own = night && this.songs.songs.filter(s => s.moment === night);
    if (this.bg && (this.bg.kind ?? "") !== (own?.length ? night : "")) { this.stopBackground(1.5); this.bgAt = now + 700; }
    if (own?.length) volume = this.level / 50 * (night === "andrum" ? 1.3 : 1.1 + .7 * tense);
    if (Math.abs(volume - (this.backAt ?? -1)) > .04) {
      this.backAt = volume;
      this.back.gain.setTargetAtTime(volume, this.ctx.currentTime, lift ? .5 : tense > .5 ? .35 : 1);
      this.muffle.frequency.setTargetAtTime(own?.length ? 6000 : lift ? 4500 : DULL, this.ctx.currentTime, lift ? .4 : 1);
    }
    if (this.bg || now < (this.bgAt ?? 0)) return;
    const list = own?.length ? own : this.songs.songs.filter(s => s.moment === "bakgrund" || s.moment === "start");
    if (!list.length) return;
    this.deck = this.deck?.filter(id => list.some(s => s.id === id)) ?? [];
    if (!this.deck.length) this.deck = list.map(s => s.id).sort(() => Math.random() - .5).filter((id, i, a) => a.length < 2 || i || id !== this.lastBack);
    const id = this.lastBack = this.deck.shift(), song = list.find(s => s.id === id), el = new Audio(), mine = this.bg = { el, kind: own?.length ? night : "" };
    try {
      const blob = await (await fetch(`/music/${id}`)).blob();
      el.src = mine.url = URL.createObjectURL(blob);
      const gain = await this.songGain(song, blob, !mine.kind) * (mine.kind ? .3 : 1);
      if (this.bg !== mine) return URL.revokeObjectURL(mine.url);
      mine.g = this.ctx.createGain();
      mine.g.gain.value = 0;
      this.ctx.createMediaElementSource(el).connect(mine.g).connect(this.muffle);
      el.currentTime = song.start;
      el.onended = () => { if (this.bg === mine) { this.bg = null; this.bgAt = performance.now() + (mine.kind ? 300 : 3000 + Math.random() * 6000); URL.revokeObjectURL(mine.url); } };
      await el.play();
      mine.g.gain.setTargetAtTime(gain, this.ctx.currentTime, 1.2);
    } catch { if (this.bg === mine) { this.bg = null; this.bgAt = performance.now() + 20000; } }
  },
  stopBackground(time) {
    const b = this.bg;
    this.bg = null;
    b.g?.gain.setTargetAtTime(0, this.ctx.currentTime, time / 3);
    setTimeout(() => { b.el.pause(); if (b.url) URL.revokeObjectURL(b.url); }, time * 1300);
  },
  calm() { // ångrat: jubel och musik hör inte längre hemma här
    if (!this.ctx) return;
    this.stopSong(.8);
    for (const a of [...this.active]) if (a.started) this.fade(a, .6);
    this.active = []; this.aim = null; this.liftUntil = 0;
    this.energy = Math.min(this.heat(), .3); this.energyAt = performance.now();
  },
  fade(a, time) {
    a.g.gain.cancelScheduledValues(this.ctx.currentTime);
    a.g.gain.setTargetAtTime(0, this.ctx.currentTime, time / 3);
    a.s.stop(this.ctx.currentTime + time * 1.7);
    if (this.chanting === a) this.chanting = null;
  },
  /* Ett enda ljud ur en grupp. Samma variant kommer aldrig två gånger i rad. */
  async layer(name, gain = 1, delay = 0, attack = 0) {
    if (!this.ctx || !this.on || !this.crowds[name]?.length) return;
    let options = this.crowds[name].filter(k => k !== this.last[name]);
    if (!options.length) options = this.crowds[name];
    const key = this.last[name] = options[Math.floor(Math.random() * options.length)], asked = this.ctx.currentTime;
    const s = this.ctx.createBufferSource(), g = this.ctx.createGain(), pan = this.ctx.createStereoPanner(), a = { name, s, g };
    this.active.push(a);
    try { s.buffer = await this.buffer(key); } catch { this.active = this.active.filter(x => x !== a); return; }
    if (!this.active.includes(a)) return; // avbruten medan den lästes in
    const full = gain * (.92 + Math.random() * .16), from = Math.max(this.ctx.currentTime, asked + delay);
    g.gain.value = full;
    if (attack) { g.gain.setValueAtTime(full * .2, from); g.gain.linearRampToValueAtTime(full, from + attack); }
    s.playbackRate.value = /sing|allsang|klapp/.test(name) ? 1 : .96 + Math.random() * .08;
    pan.pan.value = (Math.random() - .5) * .4;
    s.connect(pan).connect(g).connect(this.crowd);
    s.start(from);
    s.onended = () => { this.active = this.active.filter(x => x !== a); if (this.chanting === a) this.chanting = null; };
    a.started = true;
    return a;
  },
  /* En hel reaktion: flera lager riktiga och inspelade röster */
  react(name, delay = 0, gain = 1, row = 0) {
    if (!this.ctx || !this.on || !name) return;
    this.excite(HEAT[name] ?? 0);
    const now = performance.now();
    if (!/^(hum|nod|nice|oh)$/.test(name)) this.busyUntil = now + (/^(roar|win|cheer_big)/.test(name) ? 6000 : 2200);
    if (/^(roar|cheer_big)$/.test(name)) this.liftUntil = now + 9000; // hela salen sjunger med en stund
    gain *= .95 + Math.random() * .1;
    // Första bra pilen får lite mindre, andra som vanligt och tredje i rad mer. Jubel för hela rundan sänks aldrig.
    const dart = /^(nice|nice_big|build|build_big)$/.test(name);
    if (row === 1 && dart) gain *= .65;
    if (row >= 3 && (dart || /^(clap|cheer|cheer_big|roar)$/.test(name))) {
      gain *= 1.3;
      this.excite(.5);
      this.layer("whoop", 1.1, delay + .15);
      this.layer("clap", 1.3, delay + .35);
    }
    const joy = /^(roar|cheer|win|steal|bomb)/.test(name), sad = /^(groan|ouch)/.test(name);
    for (const a of [...this.active]) {
      // Ett stön klipper pågående jubel, och tvärtom
      const stale = /^(build|hush|whoop|hum|nod|nice|oh$)/.test(a.name) || /^lone/.test(a.name) || /sing|allsang|klapp/.test(a.name)
        || (sad && /roar|cheer|win|clap|nice|nod/.test(a.name)) || (joy && /groan|laugh/.test(a.name));
      if (!stale) continue;
      if (a.started) this.fade(a, sad ? .25 : .4);
      this.active = this.active.filter(x => x !== a);
    }
    for (const [layer, level, later = 0, attack = 0] of MIX[name] ?? [[name, 1]]) this.layer(layer, level * gain, delay + later, attack);
  },
  async chant(name, seconds, gain) {
    if (this.chanting || this.song) return;
    const a = await this.layer(name, .001, .3);
    if (!a) return;
    this.chanting = a;
    const now = this.ctx.currentTime, end = Math.min(seconds, a.s.buffer.duration - 1);
    a.g.gain.setTargetAtTime(gain, now + .3, .7);
    a.g.gain.setTargetAtTime(0, now + end - 1.5, .6);
    a.s.stop(now + end + 2);
  },
  /* Dina låtar */
  musicOn: localStorage.musik !== "av",
  hasSong(moment) { return this.on && this.musicOn && this.songs.songs.some(s => s.moment === moment); },
  pick(moment, who) {
    const all = this.songs.songs, of = k => all.filter(s => s.moment === k);
    const own = who ? of("spelare").filter(s => s.title.toLowerCase().startsWith(who.toLowerCase())) : [];
    // Saknas låt för tillfället tas en från det närmaste
    const steps = { start: ["start"], leg: ["leg"], set: ["set", "leg"], match: ["match", "set", "leg"] }[moment];
    let list = own.length ? own : steps.map(of).find(l => l.length) ?? [];
    if (list.length > 1) list = list.filter(s => s.id !== this.last.song);
    return list[Math.floor(Math.random() * list.length)];
  },
  /* Låtfiler är olika starka. Mät runt starten och räkna ut hur mycket som ska skruvas upp eller ner. */
  strength: {},
  async songGain(song, blob, dull = false) {
    const id = `${song.id}@${song.start}${dull ? "d" : ""}`;
    if (!this.strength[id]) {
      const b = await this.ctx.decodeAudioData(await blob.arrayBuffer()), x = b.getChannelData(0);
      const from = Math.min(song.start * b.sampleRate, x.length / 2) | 0, to = Math.min(x.length, from + 25 * b.sampleRate);
      let sum = 0, n = 0;
      const k = dull ? 1 - Math.exp(-2 * Math.PI * DULL / b.sampleRate) : 1;
      for (let i = from, y = 0, z = 0; i < to; i++) { y += k * (x[i] - y); z += k * (y - z); sum += z * z; n++; } // mät det som faktiskt hörs
      this.strength[id] = Math.min(8, (dull ? .05 : .17) / Math.max(Math.sqrt(sum / n), .005));
    }
    return this.strength[id];
  },
  async snippet(song, seconds, delay = 0) {
    if (!this.ctx || !this.on || !song) return;
    this.stopSong(.3);
    this.last.song = song.id;
    const el = new Audio(), g = this.ctx.createGain(), mine = this.song = { el, g, id: song.id };
    const asked = performance.now();
    let gain = 1;
    try {
      const blob = await (await fetch(`/music/${song.id}`)).blob();
      el.src = mine.url = URL.createObjectURL(blob);
      gain = await this.songGain(song, blob).catch(() => 1);
    } catch { if (this.song === mine) this.song = null; return; }
    if (this.song !== mine) return URL.revokeObjectURL(mine.url);
    g.gain.value = 0;
    this.ctx.createMediaElementSource(el).connect(g).connect(this.music);
    el.currentTime = song.start;
    el.onended = () => this.song === mine && this.stopSong(.1);
    mine.timer = setTimeout(async () => {
      try { await el.play(); } catch { return this.song === mine && this.stopSong(.1); }
      g.gain.setTargetAtTime(gain, this.ctx.currentTime, .6);
      mine.timer = setTimeout(() => this.song === mine && this.stopSong(2.5), seconds * 1000);
    }, Math.max(0, delay * 1000 - (performance.now() - asked)));
  },
  stopSong(time = 1.2) {
    const s = this.song;
    if (!s) return;
    this.song = null;
    clearTimeout(s.timer);
    s.g.gain.cancelScheduledValues(this.ctx.currentTime);
    s.g.gain.setTargetAtTime(0, this.ctx.currentTime, time / 3);
    setTimeout(() => { s.el.pause(); if (s.url) URL.revokeObjectURL(s.url); if ($("music").open) drawSongs(); }, time * 1300);
  },
  toggle() {
    this.on = !this.on;
    localStorage.ljud = this.on ? "på" : "av";
    if (this.on) this.init();
    if (this.master) this.master.gain.setTargetAtTime(this.on ? 1 : 0, this.ctx.currentTime, .05);
    if (!this.on) { this.queue = []; this.stopSong(.1); }
    soundLabel();
  },
};
const DULL = 850; // Hz: så dov är bakgrundsmusiken
// Hur uppjagad publiken blir av varje reaktion
const HEAT = { hum: .02, nod: .06, nice: .18, nice_big: .35, whoop: .25, build: .3, build_big: .7, clap_small: .1, cheer_on: .2, clap: .3, cheer: .55, cheer_big: .8, roar: 1, win_leg: .9, win_set: 1, win_match: 1, groan_big: .4, groan: .2, oh: .08, steal: .65, bomb: .8, ouch: .45, tease: .25 };
/* Vad varje reaktion byggs av: [ljud, styrka, sekunder senare, sekunder att växa]. Namn på a_ är från riktiga arenor. */
const MIX = {
  hum: [["hum", 1.2]],
  nod: [["nod", 1.7]],
  nice: [["nice", 1.6], ["clap_small", 1.2, .12]],
  nice_big: [["nice_big", 1.7], ["whoop", .7, .1]],
  build: [["build", .8], ["nice", 1.7, .1]],
  build_big: [["build_big", .9], ["nice_big", 1.3, .1], ["whoop", .5, .2]],
  clap_small: [["clap_small", 1.6], ["lone", .35, .5]],
  clap: [["clap", 1.6], ["clap_small", 1, .3], ["whoop", .4]],
  cheer: [["a_cheer", .6], ["cheer", .6], ["clap", .8, .8]],
  cheer_big: [["whoop", 1], ["a_cheer", .95, .05, .4], ["cheer_big", .5], ["clap", .8, 2]],
  roar: [["whoop", 1.2], ["a_roar", 1, .05, .5], ["a_cheer", .5, .25], ["roar", .45], ["clap", .8, 4.5]],
  oh: [["oh", 1.2]],
  groan: [["groan", 1]],
  groan_big: [["groan_big", 1], ["oh", .7, .35]],
  /* Spellägena: någon blir bestulen, retad eller får allt att rasa */
  steal: [["oh", .8], ["cheer", .65, .3], ["whoop", .9, .35], ["clap", .8, .8]],
  tease: [["nice", 1.4], ["laugh", .55, .25]],
  bomb: [["build_big", 1], ["a_cheer", .8, .45, .3], ["whoop", 1.1, .5], ["clap", .7, 1.6]],
  ouch: [["groan_big", 1], ["laugh", .7, .8]],
  win_leg: [["whoop", 1.2], ["a_roar", 1, .05, .5], ["win_leg", .6], ["a_cheer", .45, 2.2]],
  win_set: [["whoop", 1.2], ["a_roar", 1, .05, .5], ["roar", .6], ["a_cheer", .6, 2], ["win_leg", .5, 4]],
  win_match: [["whoop", 1.2], ["a_roar", 1.05, .05, .5], ["win_match", .7], ["a_cheer", .6, 2], ["a_roar", .8, 5], ["win_leg", .5, 9]],
};
