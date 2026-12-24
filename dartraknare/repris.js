/* Repriser: tv-repris av ett eller flera kast. 3D i slow motion (Kast3D) och kameraklippet när det finns. */
const Replay = (() => {
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const LOAD = 1500, RATE = 0.3, MAX = 10000; // ms att vänta på klipp, uppspelningsfart, tak per repris
  let run = null; // pågående repris

  const cue = (name, v) => { try { if (typeof Stage !== "undefined") Stage.replay(name, v); } catch {} }; // ljudet får aldrig stoppa bilden

  const SKIP = new Error("skip");
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const points = f => f === "BULL" ? 50 : f === "25" ? 25 : /^[SDT]\d+$/.test(f) ? +f.slice(1) * ({ S: 1, D: 2, T: 3 })[f[0]] : 0;
  const short = f => f === "BULL" ? "Bull" : f === "MISS" ? "Miss" : f?.[0] === "S" ? f.slice(1) : f ?? "";
  const long = f => f === "BULL" ? "50 poäng" : f === "MISS" ? "utanför" : f === "25" ? "yttre bull"
    : `${({ S: "enkel", D: "dubbel", T: "trippel" })[f?.[0]] ?? ""} ${f?.slice(1) ?? ""}`;

  /* Allt som väntar går att avbryta. */
  const race = (r, promise) => Promise.race([promise, r.stopped]).then(v => { if (r.dead) throw SKIP; return v; });
  const wait = (r, ms) => race(r, new Promise(done => setTimeout(done, ms)));
  const anim = (r, node, frames, ms, easing = "cubic-bezier(.7, 0, .2, 1)") => {
    if (!node.animate) return Promise.resolve();
    const a = node.animate(frames, { duration: ms, easing, fill: "forwards" });
    return race(r, Promise.race([a.finished.catch(() => {}), new Promise(done => setTimeout(done, ms + 100))]));
  };

  /* Hämtas som blob, så att det går att spola även om servern saknar Range. */
  async function load(r, info) {
    if (!info?.url) return null;
    const stop = new AbortController(), video = el("video");
    let url = null;
    const timer = setTimeout(() => stop.abort(), LOAD);
    try {
      const response = await fetch(info.url, { signal: stop.signal });
      if (!response.ok) return null;
      const blob = await response.blob();
      url = URL.createObjectURL(blob);
      video.muted = video.playsInline = true;
      video.preload = "auto";
      await new Promise((done, fail) => {
        video.onloadeddata = done;
        video.onerror = fail;
        stop.signal.addEventListener("abort", fail);
        video.src = url;
      });
      if (r.dead) throw SKIP;
      r.urls.push(url);
      r.videos.push(video);
      return { video, impact: +info.impact || 0 };
    } catch {
      if (url) URL.revokeObjectURL(url);
      video.removeAttribute("src");
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  const has3d = () => { try { return typeof Kast3D !== "undefined" && !!Kast3D.supported; } catch { return false; } };

  /* Vilken pil får kameraklippet: den bästa som har ett. */
  const clipDart = o => [...(o.darts ?? [])].filter(d => o.clips?.[d.id]?.url).sort((a, b) => points(b.field) - points(a.field))[0];

  function overlay(r) {
    const root = el("div");
    root.id = "replay";
    root.tabIndex = -1;
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-label", "Repris");
    root.innerHTML = `<div class="rp-stage"></div>
      <div class="rp-bug"><b>Repris</b><span></span></div>
      <p class="rp-count" hidden></p>
      <div class="rp-third"><div class="rp-who"><b></b><span></span></div><div class="rp-field"><b></b><span></span></div></div>
      <p class="rp-hint">Hoppa över med mellanslag</p>
      <div class="rp-wipe" aria-hidden="true"><i></i><div><b>Repris</b><span></span></div></div>`;
    root.addEventListener("click", e => { e.stopPropagation(); r.close(); });
    r.focus = document.activeElement;
    document.body.append(root);
    root.focus({ preventScroll: true });
    return root;
  }

  const $ = (r, sel) => r.root.querySelector(sel);

  function third(r, o, dart) {
    $(r, ".rp-who b").textContent = o.player ?? "";
    $(r, ".rp-who span").textContent = o.caption ?? "";
    $(r, ".rp-field").hidden = !dart;
    if (!dart) return;
    $(r, ".rp-field b").textContent = short(dart.field);
    $(r, ".rp-field span").textContent = long(dart.field);
  }

  /* Diagonal övergång: in över bilden, och (efter `under`) vidare ut. */
  async function wipe(r, under, word, note, hold = 180) {
    const w = $(r, ".rp-wipe");
    w.getAnimations?.({ subtree: true }).forEach(a => a.cancel());
    w.querySelector("b").textContent = word;
    w.querySelector("span").textContent = note;
    if (calm.matches) {
      await anim(r, r.root, [{ opacity: 1 }, { opacity: 0 }], 150, "linear");
      r.root.classList.add("rp-on");
      under();
      return anim(r, r.root, [{ opacity: 0 }, { opacity: 1 }], 200, "linear");
    }
    w.style.visibility = "visible";
    const shape = (a, b) => ({ clipPath: `polygon(${a}% 0, ${b}% 0, ${b - 25}% 100%, ${a - 25}% 100%)` });
    anim(r, w.querySelector("div"), [{ transform: "translateX(-9vw)" }, { transform: "translateX(9vw)" }], 560 + hold, "cubic-bezier(.2, .6, .8, .4)").catch(() => {});
    await anim(r, w, [shape(0, 0), shape(0, 125)], 280);
    r.root.classList.add("rp-on");
    under();
    await wait(r, hold);
    await anim(r, w, [shape(0, 125), shape(125, 125)], 280);
    w.style.visibility = "hidden";
  }

  function stage3d(r, o) {
    if (!has3d()) return false;
    try {
      const canvas = el("canvas", "rp-3d");
      $(r, ".rp-stage").append(canvas);
      r.k = new Kast3D(canvas, { radii: o.radii, colours: o.colours, background: null });
      r.k.resize();
      return true;
    } catch (e) {
      console.warn("Repris utan 3D:", e);
      drop3d(r);
      return false;
    }
  }
  function drop3d(r) {
    try { r.k?.destroy(); } catch {}
    r.k = null;
    r.root?.querySelector(".rp-3d")?.remove();
  }

  /* Kasten i 3D, ett i taget. Tidigare pilar sitter kvar. */
  async function throws(r, o, darts) {
    const single = darts.length === 1;
    const slow = single ? 2.8 : 1.8;
    for (let i = 0; i < darts.length; i++) {
      const d = darts[i];
      third(r, o, d);
      $(r, ".rp-field").classList.remove("rp-in");
      if (i) r.k.view("tv", calm.matches ? 0 : 250);
      cue("throw", { seconds: .62 * slow, index: i, field: d.field, final: single && o.final !== false, last: i === darts.length - 1 });
      const t = r.k.throwDart({ id: d.id, mm: d.mm, lean: d.lean, colour: o.colour, duration: 620, camera: i % 2 ? "tv" : "följ", slow });
      await race(r, Promise.race([t.impact, new Promise(done => setTimeout(done, 620 * slow + 600))]));
      $(r, ".rp-field").classList.add("rp-in");
      r.k.view("nära", calm.matches ? 0 : 450);
      await wait(r, single ? 800 : 600);
      r.k.view("nära", 0);
    }
  }

  /* Kameraklippet kring nedslaget i cirka 0,3 gångers fart. */
  async function footage(r, o, dart, clip) {
    const { video, impact } = clip;
    const from = Math.max(0, impact - 0.25), to = Math.min(video.duration || impact + 0.35, impact + 0.35);
    const frame = el("figure", "rp-clip");
    const bar = el("i");
    frame.append(video, el("figcaption", null, "Kameran"), bar);
    third(r, o, dart);
    $(r, ".rp-field").classList.add("rp-in");
    video.currentTime = from;
    video.playbackRate = video.defaultPlaybackRate = RATE;
    $(r, ".rp-stage").append(frame);
    r.root.classList.add("rp-footage");
    cue("clip");
    if (!calm.matches) await anim(r, frame, [{ clipPath: "polygon(0 0, 0 0, -20% 100%, -20% 100%)" }, { clipPath: "polygon(0 0, 120% 0, 100% 100%, -20% 100%)" }], 300);
    try { await race(r, video.play()); } catch (e) { if (e === SKIP) throw e; }
    const ms = (to - from) / RATE * 1000;
    bar.animate?.([{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], { duration: ms, fill: "forwards" });
    const until = performance.now() + ms + 250;
    let struck = false;
    while (!video.ended && !video.error && video.currentTime < to && performance.now() < until) {
      if (!struck && video.currentTime >= impact - .01) { struck = true; cue("clipHit"); }
      await wait(r, 16);
    }
    video.pause();
    await wait(r, 250);
  }

  /* En höjdpunkt. Ger false om det inte fanns något att visa. */
  async function one(r, o, number, total) {
    const darts = (o.darts ?? []).filter(d => d && Array.isArray(d.mm));
    const best = clipDart(o);
    const videos = r.videos.splice(0), urls = r.urls.splice(0); // förra höjdpunkten ligger kvar tills övergången täcker den
    const loading = best ? load(r, o.clips[best.id]) : Promise.resolve(null);
    let clip = null;
    if (!has3d() || !darts.length) {
      clip = await race(r, loading);
      if (!clip) return false;
    }
    cue(r.root ? "next" : "in");
    r.root ??= overlay(r);
    r.root.style.setProperty("--pc", o.colour ?? "var(--amber)");
    let threeD = false;
    const note = [total > 1 ? `Höjdpunkt ${number} av ${total}` : null, o.player].filter(Boolean).join(", ");
    await wipe(r, () => {
      drop3d(r);
      dispose(videos, urls);
      $(r, ".rp-stage").replaceChildren();
      r.root.classList.remove("rp-footage");
      $(r, ".rp-bug span").textContent = o.title ?? "";
      $(r, ".rp-count").hidden = total < 2;
      $(r, ".rp-count").textContent = `${number} av ${total}`;
      third(r, o, darts[0] ?? best);
      $(r, ".rp-field").classList.remove("rp-in");
      threeD = darts.length > 0 && stage3d(r, o);
    }, "Repris", note, total > 1 ? 450 : 180);

    let cap;
    const body = (async () => {
      if (threeD) {
        try {
          const ids = new Set(darts.map(d => d.id));
          r.k.setDarts((o.others ?? []).filter(d => !ids.has(d.id)).map(d => ({ id: d.id, mm: d.mm, lean: d.lean, colour: o.colour })));
          await throws(r, o, darts.slice(-3));
        } catch (e) {
          if (e === SKIP) throw e;
          console.warn("Repris utan 3D:", e);
          drop3d(r);
        }
      }
      clip ??= await race(r, loading);
      if (clip) await footage(r, o, best, clip);
      else if (!r.k) await wait(r, 1500); // varken 3D eller klipp: visa bara skylten
    })();
    await race(r, Promise.race([body, new Promise(done => cap = setTimeout(done, MAX - 1400))]));
    clearTimeout(cap);
    body.catch(() => {});
    return true;
  }

  function dispose(videos, urls) {
    for (const v of videos) { v.pause(); v.removeAttribute("src"); v.load(); v.remove(); }
    for (const u of urls) URL.revokeObjectURL(u);
  }

  function begin(items) {
    run?.close();
    const r = { dead: false, urls: [], videos: [], root: null, k: null };
    let stop;
    r.stopped = new Promise(done => stop = done);
    let resolve;
    const promise = new Promise(done => resolve = done);

    const key = e => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.key === "Tab" || /^F\d+$/.test(e.key)) return;
      e.preventDefault(); // inget av detta når spelets tangenter
      e.stopImmediatePropagation();
      if (e.type === "keydown" && !e.repeat && (e.key === " " || e.key === "Escape")) r.close();
    };
    addEventListener("keydown", key, true);
    addEventListener("keyup", key, true);

    const clear = () => {
      drop3d(r);
      dispose(r.videos.splice(0), r.urls.splice(0));
    };
    r.close = () => {
      if (r.dead) return;
      if (!r.dead && !r.done) cue("stop");
      r.dead = true;
      stop();
      removeEventListener("keydown", key, true);
      removeEventListener("keyup", key, true);
      clear();
      r.root?.remove();
      r.focus?.focus?.({ preventScroll: true });
      if (run === r) run = null;
      resolve();
    };
    run = r;

    (async () => {
      for (let i = 0; i < items.length && !r.dead; i++) {
        try { await one(r, items[i], i + 1, items.length); }
        catch (e) { if (e !== SKIP) console.warn("Repris:", e); }
      }
      if (!r.dead && r.root) {
        r.done = true;
        cue("out");
        try { await wipe(r, () => { r.root.classList.remove("rp-on"); $(r, ".rp-stage").replaceChildren(); }, "Repris", "", 0); } catch {}
      }
      r.close();
    })();
    return promise;
  }

  return {
    show: o => o ? begin([o]) : Promise.resolve(),
    reel: list => list?.length ? begin(list.filter(Boolean)) : Promise.resolve(),
    close: () => run?.close(),
    get active() { return !!run; },
  };
})();
