"""Bygger ljuden till pilar, repriser och spellägen av CC0-inspelningar och syntes.

    python verktyg/bygg_scenljud.py MAPPAR_MED_KALLORNA

Resultatet hamnar i dartraknare/scenljud. Källorna står i dartraknare/scenljud/KALLOR.md.
Allt som klingar ligger i D-dur pentatoniskt, så att ljud som råkar höras samtidigt passar ihop.
"""
import io
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

R = 44100
OUT = Path(__file__).resolve().parent.parent / "dartraknare" / "scenljud"
rng = np.random.default_rng(180)
FILES, CACHE = {}, {}


def load(name, pitch=1.0, dur=None, lo=None, hi=None, at=0.0):
    """En inspelning: trimmad till anslaget, omstämd och filtrerad. Topp 1."""
    if name not in CACHE:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(FILES[name]), "-ac", "1", "-ar", str(R), "-f", "f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, "f4").astype(float)
        CACHE[name] = x[max(0, np.argmax(np.abs(x) > np.abs(x).max() * .04) - 40):]
    x = CACHE[name][int(at * R):]
    x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)
    if dur:
        x = x[: int(dur * R)]
    x = band(x, lo, hi) if lo or hi else x.copy()
    n = min(len(x) // 4, int(.03 * R))
    x[-n:] *= np.linspace(1, 0, n)
    return x / np.abs(x).max()


def clip(name, start, dur, pitch=1.0, lo=None, hi=None):
    """En bit ur en längre inspelning, räknat i sekunder från filens början."""
    load(name)
    if (name, 0) not in CACHE:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(FILES[name]), "-ac", "1", "-ar", str(R), "-f", "f32le", "-"], capture_output=True, check=True).stdout
        CACHE[name, 0] = np.frombuffer(raw, "f4").astype(float)
    x = CACHE[name, 0][int(start * R): int((start + dur) * R)]
    x = np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)
    if lo or hi:
        x = band(x, lo, hi)
    n = min(len(x) // 3, int(.12 * R))
    x[-n:] *= np.linspace(1, 0, n) ** 1.5
    x[:40] *= np.linspace(0, 1, 40)
    return x / np.abs(x).max()


DARTS = [("792080", t) for t in (1.13, 2.19, 3.50, 4.80, 5.87, 7.01, 7.97, 8.65)]  # riktiga stålpilar i sisal
MORE = [("540132", .35), ("540132", 2.26), ("379333", 1.79), ("379333", 4.40)]


def dart(i, pitch=1.0, dur=.5, **k):
    n, t = (DARTS + MORE)[i % 12]
    return clip(n, t, dur, pitch, **k)


def band(x, lo=None, hi=None):
    n = len(x) + 2000
    f = np.fft.rfftfreq(n, 1 / R)
    g = np.ones(len(f))
    if lo:
        g /= np.sqrt(1 + (lo / np.maximum(f, 1)) ** 6)
    if hi:
        g /= np.sqrt(1 + (f / hi) ** 6)
    return np.fft.irfft(np.fft.rfft(x, n) * g, n)[: len(x)]


def t_(s):
    return np.arange(int(s * R)) / R


def sub(f0, f1, dur, decay):
    """Basfall: känns mer än det hörs."""
    t = t_(dur)
    f = f1 + (f0 - f1) * np.exp(-t * 9)
    x = np.sin(2 * np.pi * np.cumsum(f) / R)
    return np.tanh(1.6 * x) * np.exp(-decay * t) * np.minimum(1, t / .004)


def air(dur, f0, f1, peak=.9, q=1.4, power=2.2, flutter=0.0, tail=.06):
    """Luftsvep: brus genom ett bandpass som glider, starkast vid `peak` (andel av tiden)."""
    n = int(dur * R)
    k = np.linspace(0, 1, n)
    env = np.where(k < peak, (k / peak) ** power, np.clip(1 - (k - peak) / (1 - peak + 1e-9), 0, 1) ** 1.5)
    freq = f0 * (f1 / f0) ** (np.minimum(k / peak, 1) ** 1.6)
    out = np.zeros((n, 2))
    for c in range(2):
        noise, low, bp = rng.normal(size=n), 0.0, 0.0
        g = 2 * np.sin(np.pi * np.minimum(freq, 7000) / R)
        y = np.empty(n)
        for i in range(n):
            low += g[i] * bp
            bp += g[i] * (noise[i] - low - bp / q)
            y[i] = bp
        out[:, c] = y
    if flutter:
        out *= (1 - flutter * (.5 + .5 * np.sin(2 * np.pi * np.cumsum(8 + 9 * k) / R)))[:, None]
    out *= env[:, None]
    m = int(tail * R)
    out[-m:] *= np.linspace(1, 0, m)[:, None]
    return out / np.abs(out).max()


NOTE = {n: 293.66 * 2 ** (s / 12) for n, s in dict(D3=-12, A3=-5, B3=-3, D4=0, E4=2, Fs4=4, A4=7, B4=9, D5=12, E5=14, Fs5=16, A5=19, B5=21, D6=24, Fs6=28, A6=31).items()}


def mallet(note, dur=.9, decay=6.0, bright=.35):
    """Marimba med riktigt träanslag."""
    f = NOTE[note] if isinstance(note, str) else note
    t = t_(dur)
    x = np.sin(2 * np.pi * f * t) * np.exp(-decay * t) + bright * np.sin(2 * np.pi * f * 3.93 * t) * np.exp(-decay * 3.4 * t) + bright * .35 * np.sin(2 * np.pi * f * 9.2 * t) * np.exp(-decay * 8 * t)
    x *= np.minimum(1, t / .0015)
    hit = load("wood_hit_07", 1.5, .06)
    x[: len(hit)] += .16 * hit
    return x


def brass(notes, dur, attack=.05, decay=1.6):
    """Varm klang som bär upp de stora ögonblicken."""
    t = t_(dur)
    x = np.zeros((len(t), 2))
    for n in notes:
        for c, det in ((0, .9975), (1, 1.0025)):
            for h in range(1, 9):
                x[:, c] += np.sin(2 * np.pi * NOTE[n] * det * h * t + h) / h ** 1.25 * np.exp(-decay * (1 + .35 * h) * t)
    return x * np.minimum(1, t / attack)[:, None] / len(notes)


def room(x, wet=.2, rt=.7, dull=5000):
    n = int(rt * 1.2 * R)
    t = np.arange(n) / R
    out = np.concatenate([x, np.zeros((n, 2))])
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    for c in range(2):
        ir = band(np.random.default_rng(7 + c).normal(size=n), 160, dull) * np.exp(-6.9 * t / rt)
        ir[: int(.009 * R)] = 0
        ir /= np.sqrt((ir ** 2).sum())
        wetx = np.fft.irfft(np.fft.rfft(x.mean(1), size) * np.fft.rfft(ir, size), size)[: len(out)]
        out[:, c] += wet * wetx
    return out


def mix(*parts):
    """(sekund, ljud, styrka[, panorering -1..1])"""
    n = max(int(p[0] * R) + len(p[1]) for p in parts)
    out = np.zeros((n, 2))
    for at, x, gain, *pan in parts:
        i, p = int(at * R), pan[0] if pan else 0
        if x.ndim == 1:
            x = np.stack([x * np.sqrt((1 - p) / 2), x * np.sqrt((1 + p) / 2)], 1) * 1.2
        out[i: i + len(x)] += gain * x
    return out


def loud(x):
    w = int(.08 * R)
    x = np.stack([band(x[:, c], 170) + .6 * band(x[:, c], 1800) for c in (0, 1)], 1)  # örat och små högtalare hör knappt basen
    e = np.convolve((x ** 2).mean(1), np.ones(w) / w)
    return 10 * np.log10(e.max() + 1e-12)


def save(name, x, level=-16.0, drive=1.0):
    """Jämna ut mellan ljuden: samma styrka i det starkaste ögonblicket, mjuk topp, tyst svans bortklippt."""
    x = np.stack([band(x[:, c], 28) for c in (0, 1)], 1)
    if not name.startswith(("fly", "creak", "snake", "chalk")):  # bett: mer anslag och diskant, mindre grötigt mellanregister
        for c in (0, 1):
            x[:, c] += 1.1 * band(x[:, c], 2600) - .35 * band(x[:, c], 220, 480)
        fast, slow = (np.convolve(np.abs(x).max(1), np.ones(n) / n)[: len(x)] for n in (90, 2600))
        x *= (1 + .8 * np.clip(fast / (slow + 1e-4) - 1.6, 0, 1.6) / 1.6)[:, None]
    for _ in range(4):
        x *= 10 ** ((level - loud(x)) / 20)
        x = np.where(np.abs(x) > .6, np.sign(x) * (.6 + .32 * np.tanh((np.abs(x) - .6) * drive / .32)), x)
    keep = np.nonzero(np.abs(x).max(1) > 10 ** (-62 / 20))[0][-1] + 1
    x = x[:keep]
    m = min(keep // 5, int(.12 * R))
    x[-m:] *= (np.linspace(1, 0, m) ** 1.5)[:, None]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(R)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    (OUT / f"{name}.wav").write_bytes(buf.getvalue())


def cork(dur=.05, hi=3800):
    t = t_(dur)
    return band(rng.normal(size=len(t)), 500, hi) * np.exp(-t * 95) / 3


def hits():
    for i in range(8):  # den riktiga pilen, med lite mer kropp och ett andra anslag från en annan tagning
        x = mix((0, dart(i), 1), (.002, dart(i + 8, 1, .3, lo=900), .22, .15 * (-1) ** i), (0, sub(115, 66, .14, 28), .32))
        save(f"board_{i + 1}", room(x, .1, .35), -15)
    for i in (1, 2):  # väggen, och pilen som studsar i golvet
        x = mix((0, load(["slam_04", "door_close_04"][i - 1], .85, .35, None, 1100), .8), (0, load("wood_hit_04", .8, .2), .35), (.3 + .05 * i, load("metal_falling_02", 1.1, .7), .2, .3), (.34 + .05 * i, load("wood_hit_07", 1.3, .15), .25, .3))
        save(f"wall_{i}", room(x, .15, .45), -18)
    wire = lambda p: load("metal_hit_02", p, .5)
    save("acc_double", room(mix((0, wire(.8), .14), (0, mallet("A4"), .55, -.2), (.09, mallet("D5"), .7, .2)), .25, .8), -22)
    save("acc_treble", room(mix((0, wire(.9), .16), (0, mallet("D5"), .6, -.3), (.07, mallet("Fs5"), .6), (.14, mallet("A5", 1.2, 4.5), .7, .3), (.14, mallet("D6", 1.2, 4.5), .25)), .3, 1), -21)
    save("acc_bull", room(mix((0, load("gong_01", .75), .4), (0, sub(110, 55, .7, 5), .6), (.02, brass(["D4", "A4", "Fs5"], 1.4, .02, 2.4), .45), (.05, mallet("D6", 1.2, 4), .3)), .3, 1.2), -18)


def replay():
    def flights(dur, base):
        """Fenorna fladdrar i ultrarapid: tydliga luftpulser som tätnar mot tavlan."""
        t = t_(dur)
        k = t / dur
        puls = np.maximum(0, np.sin(2 * np.pi * np.cumsum(base + 16 * k ** 2) / R)) ** 3
        x = band(rng.normal(size=len(t)), 900, 3800) * puls * k ** 1.8
        return x / np.abs(x).max()

    for i in range(1, 4):
        lo, hi = 260 + 40 * i, 1500 + 260 * i
        for name, dur in (("fly_long", 1.736), ("fly_mid", 1.116)):
            x = mix((0, air(dur, lo, hi, .965, 1.8, 2.6, .25, .03), .8), (0, air(dur, 2200, 6800, .975, .9, 4.5, .2, .025), .35), (0, flights(dur, 9 + i), .5, .2))
            save(f"{name}_{i}", x[: int(dur * R)], -21)
        save(f"fly_fast_{i}", air(.7, 420 + 60 * i, 1900 + 250 * i, .93, 1.1, 3.4, .25, .05), -26)
        # först pilen i naturlig hastighet, sedan samma pil nedbromsad med dallret kvar, och bas under
        x = mix((0, dart(i), 1), (0, dart(i + 2, .5, .6), 1), (.004, dart(i + 9, .36, .5, lo=140), .5, .25), (0, sub(92, 40, .8, 5.5), .75), (.012, load("metal_hit_02", .55, .5), .1, -.3))
        save(f"slam_{i}", room(x, .3, 1.1, 5000), -13)
    x = mix((0, dart(0), 1), (0, dart(3, .5, .6), 1), (.004, dart(9, .33, .5, lo=140), .6), (0, sub(100, 34, 1.6, 2.8), .95), (0, clip("397691", 0, 2, .8, None, 3500), .28), (.01, load("gong_01", .5), .25),
            (.06, brass(["D3", "A3", "D4", "Fs4", "A4"], 2.4, .09, 1.3), .5), (.12, mallet("A5", 1.4, 3.5), .2, -.4), (.2, mallet("D6", 1.6, 3), .22, .4))
    save("slam_win", room(x, .4, 1.8, 5000), -12)
    for i in (1, 2):  # tv-övergång: svep, metallisk glans och ett distinkt slut
        x = mix((0, air(.42, 500, 5200 + 700 * i, .64, .9, 1.7), .75), (.05, load("metal_sheet_04", .55, .6), .12, -.4), (.26, sub(95, 44, .5, 8), .7), (.26, load("sfx100v2_door_03", .8, .3), .45), (.27, load("bell_03", .6, 1), .1, .4), (.27, brass(["D4", "A4", "D5"], .7, .01, 5), .3))
        save(f"wipe_{i}", room(x, .22, .7, 7000), -17)
    save("wipe_out", room(mix((0, air(.5, 4200, 600, .3, .9, 1.4), .8), (.02, load("metal_sheet_04", .7, .4), .1)), .15, .5), -21)
    save("sign", room(mix((0, load("wood_close_02", 1.1, .2), .7), (0, load("metal_hit_04", .9, .2), .12), (.01, mallet("A5", .7, 7), .3), (.07, mallet("D6", .9, 6), .35)), .22, .7), -21)


def erovra():
    for i, (a, b) in enumerate((("A3", "D4"), ("B3", "E4"), ("D4", "Fs4")), 1):  # fältet fylls och låses med ett tungt slag
        x = mix((0, air(.58, 220, 1500, .92, 1.2, 2), .4), (.53, clip("691986", 1.41, .8, .95), .75), (.53, load("wood_close_01", .7, .4), .7), (.53, sub(125, 48, .5, 8), 1), (.535, load("metal_close_01", .7, .6), .28, .2),
                (.55, brass([a, b], .9, .015, 3.2), .55), (.55, mallet(b, .9, 6), .3))
        save(f"claim_{i}", room(x, .25, .9), -15)
    for i in (1, 2):
        x = mix((0, clip("569510", 0, .98, .9 - .1 * i), .7, -.2), (0, load(f"wood_breaking_0{i}", .6, .7), .6), (0, dart(4 + i, .5, .5), .5), (.01, sub(105, 38, .6, 7), 1), (.02, clip("189575", 0, .9, .8), .22, .4), (.1, air(.34, 3400, 420, .2, 1, 1), .3))
        save(f"steal_{i}", room(x, .22, .8), -14)
    for i in range(1, 4):  # ett block till på muren, tyngre för varje nivå
        x = mix((0, clip("691986", 1.41, .7, 1.12 - .13 * i), .9), (0, sub(145 - 18 * i, 52, .35, 11), .8), (.1, clip("655622", .18, .4, .8), .35, -.2), (.015, load("metal_close_01", .9 - .08 * i, .5), .24, .2), (.03, brass([["D3", "A3", "D4"][i - 1]], .6, .01, 5), .35))
        save(f"shield_{i}", room(x, .2, .7), -16)
    for i in (1, 2):
        x = mix((0, clip("542330", .46, 1, .8 + .08 * i), .9), (0, dart(5 + i, .6, .4), .45), (0, load("wood_cracking_02", .6, .3), .35, .3), (0, sub(110, 46, .35, 11), .8), (.08, clip("655350", .67, .6, .9), .45, -.3))
        save(f"damage_{i}", room(x, .18, .6), -15)
    x = mix((0, clip("560510", 0, 2.7), 1), (0, clip("397691", 0, 3.2, .9), .8), (0, sub(115, 27, 2, 2.2), 1), (.35, clip("569510", 0, .98, .7), .3, -.5), (.6, clip("567249", 0, 1.3, .8), .16, .5), (.03, clip("132929", 1.7, 2.6), .2))
    save("bomb", room(x, .25, 1.6, 6000), -12)


def tre_i_rad():
    for i in (1, 2, 3):  # ett kritstreck
        t = t_(.24)
        grain = np.interp(t, np.linspace(0, .24, 60), rng.uniform(.35, 1, 60))
        chalk = band(rng.normal(size=len(t)), 1500 + 250 * i, 6500) * grain * np.minimum(1, t / .01) * (1 - t / .24) ** .7 / 4
        x = mix((0, chalk, .5, .15 * (i - 2)), (0, load("wood_misc_08", 1.2, .15), .5), (0, load("wood_hit_07", .9, .2), .3))
        save(f"chalk_{i}", room(x, .12, .35), -21)
    save("mark", room(mix((0, load("wood_close_02", .8, .3), .6), (0, sub(130, 65, .3, 13), .6), (0, dart(1, .7, .3), .4), (.02, brass(["D4", "A4"], .5, .01, 5), .45), (.02, mallet("D5", .9, 6), .3)), .22, .7), -18)
    run = [(.3 + .055 * k, mallet(n, 1, 5), .35, -.6 + .24 * k) for k, n in enumerate(("D5", "Fs5", "A5", "B5", "D6", "Fs6"))]
    save("line", room(mix((0, air(.4, 400, 3600, .85, 1, 1.6), .5), (.3, sub(110, 50, .8, 5), .8), (.3, load("wood_slam_02", .7, .4), .5), (.3, clip("397691", 0, 1.2, .8, None, 2500), .25), (.3, brass(["D4", "A4", "D5"], .3, .01, 5), .5), (.47, brass(["E4", "B4", "E5"], .3, .01, 5), .5), (.64, brass(["D4", "Fs4", "A4", "D5", "Fs5"], 2, .015, 1.3), .85), (.64, load("gong_01", .8), .3), (.64, sub(100, 45, .8, 5), .7), *run), .35, 1.4), -14)


def derby():
    for steps in (1, 2, 3):  # riktiga hovar, i takt med benen i animationen
        x = mix((0, clip("165532", 2.41 if steps < 3 else 3.34, .95 + .1 * steps, 1), .9, -.2), (0, clip("703938", 1.32, 1.1, 1.05), .35, .2), (0, clip("165532", 3.83, .93, .8, None, 700), .5),
                (0, air(.9, 300, 900, .6, 1.2, 1.2), .12), *[(.9 + .07 * k, mallet(n, .8, 6), .3, 0) for k, n in enumerate(("A4", "D5", "Fs5")[:steps])])
        save(f"gallop_{steps}", room(x, .12, .5), -16)
    x = mix((0, clip("703938", 2.86, .5, .8), .7), (.02, air(.5, 1800, 260, .15, 1.2, 1), .4), (.3, clip("165532", .71, .4, .75), .6), (.62, clip("691986", 1.41, .6, .8), .5), (.62, sub(95, 42, .4, 9), .8), (.64, clip("567249", 0, .5, .9), .16, .3), (.05, brass(["B3"], .35, .02, 5), .3), (.3, brass(["A3"], .5, .02, 4), .35))
    save("shoved", room(x, .15, .5), -17)


def tornet():
    bits = [("542330", .46, 1.4), ("569510", 0, .98), ("567249", .02, 1.5), ("691986", 1.41, 1), ("655350", .67, .8)]
    for i in (1, 2, 3):
        parts = [(0, dart(i, .55, .5), .6), (0, sub(120 - 12 * i, 40, .3 + .2 * i, 11 - 2 * i), .6 + .15 * i)]
        for k in range(1 + 2 * i):
            n, a, d = bits[(k + i) % 5]
            parts.append((.02 + .16 * k, clip(n, a, d, .72 + .12 * ((k * 2 + i) % 4)), .75 - .07 * k, .6 * (-1) ** k * min(1, k / 2)))
        save(f"bricks_{i}", room(mix(*parts), .18, .8), -18 + 1.5 * i)
    parts = [(0, load("wood_breaking_01", .5, .9), .45), (.08, clip("397691", 0, 2.6, .7, None, 1800), .6), (.1, sub(85, 28, 1.7, 2.2), 1), (.15, clip("132929", 3.4, 2.4, .9), .5)]
    parts += [(.1 + .085 * k, clip(*bits[k % 5], .6 + .1 * (k % 4)), .75 - .045 * k, .75 * (-1) ** k * min(1, k / 3)) for k in range(11)]
    save("collapse", room(mix(*parts), .22, 1.2, 5500), -13)


def ormar():
    save("hop", room(mix((0, mallet("D5", .5, 9), .7), (0, load("plop_01", 1), .25)), .15, .5), -19)
    notes = ["D4", "E4", "Fs4", "A4", "B4", "D5", "E5", "Fs5", "A5", "B5", "D6"]
    parts = [(.066 * k, mallet(n, .8, 6), .4 + .02 * k, -.5 + .1 * k) for k, n in enumerate(notes)] + [(.066 * k, load("wood_hit_05", 1.1 + .05 * k, .1), .22, -.5 + .1 * k) for k in range(11)]
    save("ladder", room(mix(*parts, (.74, mallet("A6", 1.2, 4), .2), (.74, brass(["D4", "A4", "Fs5"], 1.1, .03, 2.6), .35)), .28, 1), -16)
    t = t_(.95)
    hiss = band(rng.normal(size=len(t)), 3200, 10000) / 4 * np.minimum(1, t / .05) * (1 - t / .95) ** .9 * (.55 + .45 * np.sin(2 * np.pi * np.cumsum(15 - 7 * t) / R) ** 2)
    skin = band(rng.normal(size=len(t)), 500, 2200) / 4 * np.sin(np.pi * t / .95) * (.5 + .5 * np.sin(2 * np.pi * np.cumsum(9 - 4 * t) / R) ** 2)  # kroppen mot underlaget
    fall = [(.07 * k, mallet(n, .5, 9), .42 - .02 * k, .5 - .1 * k) for k, n in enumerate(("D6", "B5", "A5", "Fs5", "E5", "D5", "B4", "A4", "Fs4", "E4", "D4"))]
    save("snake", room(mix((0, hiss, .9, -.2), (0, skin, .8, .1), *fall, (.8, dart(6, .6, .4), .6), (.8, sub(95, 42, .5, 8), .9)), .2, .7), -16)


def limbo():
    for i in (1, 2):
        save(f"creak_{i}", room(mix((0, load(f"wood_squeak_0{i}", .55, .7), .5), (.03, load("wood_cracking_01", .6, .3), .12)), .15, .4), -25)
    x = mix((0, air(1.05, 220, 900, .55, 1.4, 1.6, .2, .2), .4), (.75, load("wood_hit_07", .8, .2), .35, .4), (.98, mallet("D5", .8), .5, -.2), (1.06, mallet("Fs5", .8), .5), (1.14, mallet("A5", 1.2, 4.5), .6, .2),
            (1.25, load("wood_squeak_01", .7, .4), .16), (1.62, load("wood_close_02", .9, .3), .6), (1.62, load("metal_hit_03", .9, .3), .2))
    save("under", room(x, .22, .8), -17)
    x = mix((0, air(.6, 240, 800, .9, 1.3, 1.8), .3), (.42, load("sfx100v2_metal_05", .7, .5), .4, -.3), (.62, load("slam_02", .75, .6), .9), (.62, clip("691986", 1.41, .5, .7, None, 1800), .6), (.62, sub(95, 40, .6, 6), 1.1), (.98, load("wood_falling_05", .8, .8), .7, .3), (1.08, load("metal_falling_01", .8, 1.4), .28, .4), (1.12, load("wood_hit_03", .7, .3), .5, .2))
    save("rod_fall", room(x, .22, .8), -14)


def klassiska():
    save("closed", room(mix((0, load("lock_open_01", .8, .7, None, None, .3), .35), (0, load("wood_close_01", .8, .3), .7), (0, sub(125, 55, .35, 12), .7), (0, dart(2, .6, .4), .5), (.04, brass(["D4", "A4"], .7, .01, 4), .5)), .22, .7), -17)
    for i in (1, 2):
        x = mix((0, clip("244238", .3, 1.2) if i == 1 else clip("610984", 0, .6, .9), .9), (0, clip("189575", 0, .95, 1.05), .45, .3), (0, load("wood_hit_08", .8, .3), .5), (.01, sub(110, 50, .35, 11), .6), (.13, clip("244238", 1.2, .35), .2, -.4))
        save(f"glass_{i}", room(x, .25, .8), -15)
    x = mix((0, air(.3, 700, 5200, .8, 1, 1.6), .35), (.2, load("metal_hit_02", .5, .9), .4, -.2), (.2, load("bell_03", .55, 1.6), .22, .3), (.21, load("metal_sheet_04", .7, .5), .3), (.2, sub(85, 41, .9, 5), .8), (.22, brass(["D3", "A3", "D4"], 1.5, .04, 2.2), .4))
    save("blade", room(x, .35, 1.4), -15)
    save("out", room(mix((0, brass(["B3", "D4", "Fs4"], .5, .03, 3), .5), (.3, brass(["D3", "A3"], 1.3, .04, 2), .7), (.3, load("gong_02", .7), .3), (.3, sub(75, 34, 1.1, 4), .9)), .35, 1.3), -15)


def knappar():
    """Korta, torra ljud av trä, stål och marimba: samma material som tavlan."""
    wood = lambda p, d=.09: load("wood_hit_07", p, d)
    for i, p in enumerate((1.25, 1.4), 1):
        save(f"ui_tap_{i}", room(mix((0, wood(p), .8), (0, load("click_001", .9, .06), .35), (0, sub(210, 120, .07, 45), .5)), .06, .2), -25)
    for i, n in enumerate(("A5", "Fs5"), 1):  # ett val i en lista
        save(f"ui_pick_{i}", room(mix((0, wood(1.7, .05), .5), (.004, mallet(n, .3, 17, .2), .5)), .08, .25), -26)
    save("ui_open", room(mix((0, wood(1.1), .6), (0, air(.2, 700, 3200, .7, .9, 2), .22), (.02, mallet("D5", .4, 12), .4), (.075, mallet("A5", .45, 11), .45)), .12, .35), -24)
    save("ui_back", room(mix((0, wood(.95), .7), (.01, mallet("A5", .35, 14), .35), (.065, mallet("D5", .4, 13), .4)), .12, .35), -25)
    save("ui_go", room(mix((0, dart(1, 1.15, .22), .7), (0, sub(170, 80, .16, 20), .7), (.012, mallet("D5", .4, 11), .4), (.012, mallet("A5", .4, 11), .35)), .12, .4), -22)
    save("ui_start", room(mix((0, air(.3, 400, 4200, .93, 1, 2.2), .4), (.27, dart(0), 1), (.27, dart(3, .6, .4), .6), (.27, sub(120, 48, .6, 7), 1), (.28, brass(["D4", "A4", "D5", "Fs5"], 1.3, .012, 2.6), .7), (.3, mallet("D6", .9, 6), .25, .3)), .25, 1), -16)


def traning():
    """Träningens ljud: samma marimba som knapparna, dovare och utan publik."""
    for i, n in enumerate(("D5", "Fs5", "A5"), 1):  # tre toner, så att en rad träffar klättrar
        save(f"tr_hit_{i}", room(mix((0, mallet(n, .5, 9, .15), .6)), .12, .4), -25)
    save("tr_goal", room(mix((0, mallet("D5", .6, 7), .5), (.09, mallet("A5", .8, 6), .55)), .16, .6), -23)
    save("tr_pass", room(mix((0, mallet("D5", .6, 7), .5), (.11, mallet("Fs5", .6, 7), .5), (.22, mallet("A5", 1, 5), .6)), .18, .8), -22)
    save("tr_retry", room(mix((0, mallet("A4", .5, 8), .5), (.14, mallet("Fs4", .8, 6), .5)), .14, .6), -26)
    save("tr_level", room(mix((0, sub(110, 55, .5, 8), .5), (0, brass(["D4", "A4", "D5"], 1.4, .03, 2.2), .45), (.05, mallet("D5", .7, 6), .4), (.2, mallet("A5", .8, 5), .45), (.35, mallet("D6", 1.2, 4), .4)), .25, 1.1), -20)


if __name__ == "__main__":
    for f in (f for d in sys.argv[1:] for f in Path(d).rglob("*")):
        if f.suffix in (".ogg", ".wav", ".mp3") and not f.name.startswith("._"):
            FILES.setdefault(f.stem, f)  # tools_* finns i två paket och används inte
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.wav"):
        if not f.name.startswith("z_"):  # zombierna byggs av bygg_zombieljud.py
            f.unlink()
    for build in (hits, replay, erovra, tre_i_rad, derby, tornet, ormar, limbo, klassiska, knappar, traning):
        build()
    print(len(list(OUT.glob("*.wav"))), "ljud")
