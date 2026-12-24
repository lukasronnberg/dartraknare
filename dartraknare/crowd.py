"""Bygger publikljuden av inspelade röster.

Varje jubel är 40-150 skrik från olika personer, spridda i sidled, avstånd och tid.

    uv run python -m dartraknare.crowd
"""

import io
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .caller import FOLDER

RATE = 32000
SOURCE = FOLDER / "publik" / "original"
TARGET = FOLDER / "publik"

# Skriken i den ordning de spelades in, se training/record_crowd.py
JOY = ("yeah", "woo", "come_on", "get_in", "way", "yes", "aah")
PAIN = ("oh", "aw", "no", "ooh", "close", "ugh")
NERVES = ("rise", "go_on", "shh", "ooh_up", "come_then", "chuckle", "breakfast")
LAUGHS = ("laugh", "laugh_b", "laugh_c", "laugh_d")


def read(f):
    with wave.open(str(f)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        rate = w.getframerate()
    n = int(len(x) * RATE / rate)
    return np.interp(np.arange(n) * rate / RATE, np.arange(len(x)), x)


def split(x, count):
    """Delar inspelningen vid de `count - 1` längsta pauserna."""
    hop = RATE // 100
    e = np.array([np.sqrt((x[i: i + 2 * hop] ** 2).mean()) for i in range(0, len(x) - 2 * hop, hop)])
    loud = e > 0.04 * np.percentile(e, 98)
    on = np.flatnonzero(loud)
    if len(on) == 0:
        return []
    pauses, i = [], on[0]
    while i <= on[-1]:
        j = i
        while j <= on[-1] and not loud[j]:
            j += 1
        if j - i > 12:
            pauses.append((j - i, i, j))
        i = max(j, i + 1)
    cuts = sorted(sorted(pauses, reverse=True)[: count - 1], key=lambda p: p[1])
    starts = [on[0]] + [j for _, _, j in cuts]
    ends = [i for _, i, _ in cuts] + [on[-1]]
    return [x[max(0, a - 1) * hop: (b + 3) * hop] for a, b in zip(starts, ends)]


def bank():
    """Alla skrik: namn -> lista av ljud, ett per person."""
    out = {}
    for mood, names in (("jubel", JOY), ("ston", PAIN), ("spanning", NERVES), ("skratt", LAUGHS)):
        for f in sorted(SOURCE.glob(f"{mood}-*.wav")):
            parts = split(read(f), len(names))
            if len(parts) != len(names):
                parts = [max(parts, key=len)] * len(names) if parts and mood != "spanning" else []
            for name, p in zip(names, parts):
                if 0.15 * RATE < len(p) < 5 * RATE:
                    out.setdefault(name.split("_")[0] if mood == "skratt" else name, []).append(p / np.sqrt((p**2).mean()))
    out["talk"] = [p / np.sqrt((p**2).mean()) for p in map(read, sorted(SOURCE.glob("prat-*.wav")))]
    return out


def lowpass(x, cut):
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.fft.irfft(np.fft.rfft(x) / np.sqrt(1 + (f / cut) ** 4), len(x))


def add(out, x, at, pan, gain):
    i = int(at * RATE)
    x = x[: max(0, len(out) - i)]
    a = (pan + 1) * np.pi / 4
    out[i: i + len(x), 0] += x * gain * np.cos(a)
    out[i: i + len(x), 1] += x * gain * np.sin(a)


def person(clips, rng, far, speeds=(0.87, 1.14)):
    """Ett skrik med lite annan tonhöjd. Långt bort låter det dovare."""
    x = clips[rng.integers(len(clips))]
    speed = rng.uniform(*speeds)
    x = np.interp(np.arange(0, len(x) - 1, speed), np.arange(len(x)), x)
    k = min(len(x) // 4, RATE // 50)
    x = x.copy()
    x[:k] *= np.linspace(0, 1, k)
    x[-k:] *= np.linspace(1, 0, k)
    return lowpass(x, 6500 - 4200 * far) if far > 0.3 else x


def shout(b, rng, seconds, layers, rise=0.12, speeds=(0.87, 1.14), longest=9, near=0.0):
    """`layers` är (skrik, antal personer, starttid, styrka)."""
    out = np.zeros((int(seconds * RATE), 2))
    for names, people, start, gain in layers:
        clips = [c for n in names for c in b.get(n, []) if len(c) < longest * RATE]
        for _ in range(people if clips else 0):
            far = near + (1 - near) * rng.uniform(0, 1) ** 0.6
            at = start + abs(rng.normal(0, rise)) + 0.03 * far
            if at < seconds - 0.1:
                add(out, person(clips, rng, far, speeds), at, rng.uniform(-0.95, 0.95), gain * (1.25 - far) / np.sqrt(people) * 2)
    return out


def claps(rng, seconds, people, fade_in=0.25, fade_out=0.5):
    """Applåder av enskilda handklapp, så att de smattrar i stället för att brusa."""
    out = np.zeros((int(seconds * RATE), 2))
    t = np.arange(int(0.05 * RATE)) / RATE
    for _ in range(people):
        f, far = rng.uniform(700, 1900), rng.uniform(0, 1)
        noise = rng.normal(size=len(t))
        spectrum = np.fft.rfft(noise)
        q = np.fft.rfftfreq(len(t), 1 / RATE)
        hit = np.fft.irfft(spectrum * (np.exp(-((np.log2(np.maximum(q, 1) / f) / 0.55) ** 2)) + 0.12), len(t)) * np.exp(-t * rng.uniform(110, 220))
        hit /= np.abs(hit).max()
        pan, gap = rng.uniform(-0.95, 0.95), rng.uniform(0.18, 0.3)
        at = rng.uniform(0, fade_in + 0.4)
        stop = seconds * (1 - fade_out * rng.uniform(0, 1))
        while at < stop - 0.06:
            add(out, hit, at, pan, (1.2 - 0.8 * far) * rng.uniform(0.6, 1))
            at += gap * rng.uniform(0.88, 1.12)
    return out


def beat(rng, seconds, people):
    """Publiken klappar i takt, snabbare och snabbare."""
    out, at, gap = np.zeros((int(seconds * RATE), 2)), 0.1, 0.62
    t = np.arange(int(0.05 * RATE)) / RATE
    hits = []
    for _ in range(people):
        q = np.fft.rfftfreq(len(t), 1 / RATE)
        shape = np.exp(-((np.log2(np.maximum(q, 1) / rng.uniform(700, 1900)) / 0.55) ** 2)) + 0.12
        h = np.fft.irfft(np.fft.rfft(rng.normal(size=len(t))) * shape, len(t)) * np.exp(-t * rng.uniform(110, 220))
        hits.append((h / np.abs(h).max(), rng.uniform(-0.95, 0.95), rng.uniform(0.3, 1), rng.uniform(0, 3)))
    while at < seconds - 0.2:
        for h, pan, gain, joins in hits:
            if at > joins:
                add(out, h, max(0, at + rng.normal(0, 0.022)), pan, gain * rng.uniform(0.7, 1))
        at, gap = at + gap, max(0.3, gap * 0.975)
    return out


def room(x, rng, amount=0.28, seconds=1.1):
    """Salen: tidiga studsar och en kort svans."""
    t = np.arange(int(seconds * RATE)) / RATE
    n = len(x) + len(t)
    out = np.pad(x, ((0, len(t)), (0, 0)))
    for c in (0, 1):
        tail = lowpass(rng.normal(size=len(t)) * np.exp(-6.5 * t / seconds), 3200)
        for _ in range(7):
            tail[int(rng.uniform(0.012, 0.09) * RATE)] += rng.uniform(4, 9) * np.abs(tail).max()
        wet = np.fft.irfft(np.fft.rfft(x[:, c], n) * np.fft.rfft(tail, n), n)
        out[:, c] += wet * amount * np.sqrt((x[:, c] ** 2).mean()) / max(np.sqrt((wet**2).mean()), 1e-9)
    return out


def ends(x, fade=0.6):
    k = min(len(x) // 2, int(fade * RATE))
    x = x.copy()
    x[-k:] *= (np.linspace(1, 0, k) ** 1.5)[:, None]
    return x


def level(x, rms, peak=0.9):
    loud = np.sqrt((x**2).mean(1))
    active = np.sqrt((loud[loud > 0.2 * loud.max()] ** 2).mean())
    x = x * rms / active
    # Mjuk toppbegränsning: sänk hela ljudet en kort stund kring varje topp i stället för att kapa den
    step = RATE // 500
    tops = np.abs(x).max(1)
    tops = np.pad(tops, (0, -len(tops) % step)).reshape(-1, step).max(1)
    pad = np.pad(tops, 6, mode="edge")
    wide = np.max([pad[k: k + len(tops)] for k in range(13)], axis=0)
    gain = np.minimum(1, peak / np.maximum(wide, 1e-9))
    w = np.hanning(9)[1:-1]
    gain = np.convolve(np.pad(gain, 3, mode="edge"), w / w.sum(), "valid")
    return np.clip(x * np.interp(np.arange(len(x)), (np.arange(len(gain)) + 0.5) * step, gain)[:, None], -peak, peak)


def blend(voices, hands, share):
    """Lägger applåder under rösterna med en given andel."""
    n = max(len(voices), len(hands))
    a, b = (np.pad(v, ((0, n - len(v)), (0, 0))) for v in (voices, hands))
    return a + b * share * np.sqrt((a**2).mean()) / max(np.sqrt((b**2).mean()), 1e-9)


def chatter(b, rng, seconds, people, gain_range, extra=()):
    """Sorl som går runt utan skarv."""
    n = int(seconds * RATE)
    out = np.zeros((n, 2))
    for _ in range(people):
        x = b["talk"][rng.integers(len(b["talk"]))]
        speed = rng.uniform(0.9, 1.12)
        x = np.interp(np.arange(0, len(x) - 1, speed), np.arange(len(x)), x)
        x = np.resize(np.roll(x, rng.integers(len(x))), n)
        far = rng.uniform(0.25, 1)
        x = np.roll(lowpass(x, 5200 - 3600 * far), rng.integers(n))
        a = (rng.uniform(-0.95, 0.95) + 1) * np.pi / 4
        g = rng.uniform(*gain_range) * (1.3 - far)
        out[:, 0] += x * g * np.cos(a)
        out[:, 1] += x * g * np.sin(a)
    out /= np.sqrt(people)
    for names, count, gain in extra:
        clips = [c for k in names for c in b.get(k, [])]
        for _ in range(count if clips else 0):
            x = person(clips, rng, rng.uniform(0.4, 1))
            add(out, x, rng.uniform(0, seconds - len(x) / RATE - 0.05), rng.uniform(-0.9, 0.9), gain * rng.uniform(0.5, 1))
    wet = room(np.concatenate([out, out]), rng, 0.35)
    return wet[n: 2 * n]


def aim(b, rng, seconds=6.5):
    """"Ooooh" som växer när spelaren siktar. Folk faller in en efter en, håller i sig och tonar ut av sig själva."""
    waves = np.arange(0, seconds - 1.8, 0.28)
    layers = [(("rise", "ooh_up", "ooh"), int(9 + 16 * min(1, t / 1.8)), t, 0.25 + 0.75 * min(1, t / 1.8)) for t in waves]
    x = shout(b, rng, seconds, layers, 0.2, (0.88, 1.08), 2.4, 0.4)
    # Varje våg är normerad efter antal, så höj och sänk helheten mjukt
    t = np.linspace(0, seconds, len(x))
    return x * np.interp(t, [0, 0.3, 2, seconds - 1.8, seconds], [0, 0.25, 1, 0.9, 0])[:, None]


def sigh(b, rng, seconds, people, fall=0.05, spread=0.2):
    """En suck: många "ååh" som sjunker i tonhöjd tillsammans."""
    out = np.zeros((int(seconds * RATE), 2))
    clips = [c for n in ("aw", "oh", "ooh") for c in b[n] if len(c) < 2.4 * RATE]
    for _ in range(people):
        x = clips[rng.integers(len(clips))]
        n = int(len(x) * 1.2)
        speed = np.linspace(1, 1 - fall * rng.uniform(0.6, 1.3), n) * rng.uniform(1.0, 1.32)
        at = np.cumsum(speed)
        x = np.interp(at[at < len(x) - 1], np.arange(len(x)), x)
        k = min(len(x) // 4, RATE // 30)
        x[:k] *= np.linspace(0, 1, k)
        x[-3 * k:] *= np.linspace(1, 0, len(x[-3 * k:]))
        far = rng.uniform(0.15, 1)
        start = abs(rng.normal(0, spread)) + 0.03 * far
        if start < seconds - 0.2:
            add(out, lowpass(x, 6500 - 4000 * far), start, rng.uniform(-0.95, 0.95), (1.25 - far) / np.sqrt(people) * 2)
    return out


def lone(b, rng):
    """En ensam röst någonstans i salen."""
    clips = [c for n in ("come_on", "go_on", "woo") for c in b[n]]
    out = np.zeros((int(2.6 * RATE), 2))
    add(out, person(clips, rng, rng.uniform(0.65, 1), (0.95, 1.1)), 0, rng.uniform(-0.8, 0.8), 1)
    return room(out, rng, 0.5)


def hum(b, rng):
    """Ett kort sus av småprat efter en vanlig pil."""
    x = chatter(b, rng, 2.4, 22, (0.5, 1))
    t = np.linspace(0, 1, len(x))
    return x * (np.minimum(1, t / 0.12) * np.clip((1 - t) / 0.7, 0, 1))[:, None]


ALL_JOY = ("yeah", "woo", "way", "aah")


def recipes():
    """namn -> (antal varianter, ljudnivå, funktion)."""
    v = shout
    return {
        "murmur": (1, 0.075, lambda b, r: chatter(b, r, 26, 34, (0.4, 1), ((("laugh",), 3, 0.25),))),
        "murmur_high": (1, 0.11, lambda b, r: chatter(b, r, 26, 46, (0.6, 1), ((("woo", "yeah", "come_on", "go_on"), 12, 0.35), (("laugh",), 4, 0.3)))),
        "murmur_tense": (1, 0.035, lambda b, r: chatter(b, r, 26, 7, (0.4, 1), ((("go_on", "come_then", "come_on"), 6, 0.2),))),
        "whoop": (3, 0.10, lambda b, r: v(b, r, 2.2, ((("woo", "yes", "way"), 40, 0, 1), (("go_on", "come_on"), 12, 0.3, 0.8)), 0.25, longest=1.6, near=0.45)),
        "build": (3, 0.11, lambda b, r: v(b, r, 2.4, ((("ooh_up", "woo"), 50, 0, 1), (("go_on", "come_on"), 25, 0.35, 0.55)), 0.28, (0.98, 1.25), 1.6, 0.45)),
        "build_big": (3, 0.19, lambda b, r: v(b, r, 4.2, ((("rise", "ooh_up"), 60, 0, 1), (("rise", "woo", "come_on"), 40, 0.7, 1.1)), 0.35)),
        "hush": (3, 0.06, lambda b, r: v(b, r, 2.2, ((("ooh_up",), 45, 0, 1), (("go_on", "come_then", "come_on"), 22, 0.45, 0.8)), 0.35, (0.95, 1.25), 1.4, 0.5)),
        "hum": (4, 0.10, hum),
        "nod": (3, 0.09, lambda b, r: blend(hum(b, r), claps(r, 1.9, 9, 0.3, 0.8), 0.7)),
        "nice": (5, 0.12, lambda b, r: blend(v(b, r, 2.2, ((("yes", "yeah", "woo"), 14, 0, 1),), 0.2, longest=1.8, near=0.45), claps(r, 2.4, 40, 0.2, 0.75), 1.3)),
        "nice_big": (5, 0.17, lambda b, r: blend(v(b, r, 2.8, ((ALL_JOY, 36, 0, 1), (("yes", "woo"), 10, 0.4, 0.8)), 0.18, longest=2, near=0.35), claps(r, 3.2, 65, 0.2, 0.7), 0.9)),
        "aim": (4, 0.15, aim),
        "oh": (5, 0.12, lambda b, r: sigh(b, r, 1.7, 45, 0.04, 0.2)),
        "groan": (5, 0.23, lambda b, r: blend(sigh(b, r, 2.3, 50, 0.05, 0.22), v(b, r, 2.3, ((("no", "close"), 7, 0.3, 1),), 0.25, near=0.3), 0.4)),
        "groan_big": (5, 0.30, lambda b, r: blend(sigh(b, r, 3.2, 60, 0.07, 0.26), v(b, r, 3.2, ((("no", "close"), 16, 0.35, 1), (("ugh", "aw"), 12, 0.9, 0.8)), 0.3, near=0.2), 0.6)),
        "lone": (6, 0.10, lone),
        "clap_small": (4, 0.06, lambda b, r: claps(r, 2.8, 16, 0.5, 0.8)),
        "cheer_on": (4, 0.12, lambda b, r: blend(v(b, r, 3.0, ((("come_on", "go_on"), 9, 0, 1),), 0.45, (0.9, 1.02), near=0.6), claps(r, 3.0, 34, 0.5, 0.8), 1.5)),
        "laugh": (3, 0.13, lambda b, r: v(b, r, 3, ((("laugh",), 35, 0, 1), (("laugh",), 16, 0.8, 0.8)), 0.4, (0.95, 1.2), near=0.35)),
        "klapp": (1, 0.13, lambda b, r: blend(v(b, r, 14, tuple((("yes", "woo", "go_on", "come_on"), 4, t, 0.5) for t in range(1, 13, 2)), 0.6), beat(r, 14, 70), 2.2)),
        "clap": (3, 0.09, lambda b, r: blend(v(b, r, 2.8, ((("yes", "woo"), 5, 0.1, 1),), 0.4), claps(r, 3.0, 45), 1.6)),
        "cheer": (3, 0.17, lambda b, r: blend(v(b, r, 3.4, ((ALL_JOY, 45, 0, 1), (("come_on", "yes"), 12, 0.4, 0.9)), 0.18), claps(r, 3.8, 60), 0.6)),
        "cheer_big": (3, 0.23, lambda b, r: blend(v(b, r, 4.6, ((ALL_JOY, 85, 0, 1), (("come_on", "yes", "woo"), 40, 0.7, 0.9)), 0.18), claps(r, 5, 80), 0.5)),
        "roar": (3, 0.30, lambda b, r: blend(v(b, r, 7.5, ((ALL_JOY, 140, 0, 1.2), (ALL_JOY, 90, 1.1, 1.1), (("woo", "get_in", "come_on"), 60, 2.4, 0.9),
                                                            (("woo", "yes"), 30, 3.8, 0.7)), 0.25), claps(r, 8.5, 100), 0.45)),
        "win_leg": (3, 0.26, lambda b, r: blend(v(b, r, 5.6, ((("yeah", "get_in", "way"), 110, 0, 1.1), (("woo", "yes"), 50, 1.2, 0.9)), 0.18), claps(r, 6.5, 100), 0.6)),
        "win_match": (2, 0.31, lambda b, r: blend(v(b, r, 11, ((ALL_JOY, 150, 0, 1.2), (("get_in", "yeah", "woo"), 110, 1.5, 1.1), (ALL_JOY, 80, 3.4, 1),
                                                                (("woo", "come_on", "yes"), 60, 5.5, 0.9)), 0.35), claps(r, 13, 120), 0.6)),
    }


def write(name, x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    tmp = TARGET / f"{name}.tmp"
    tmp.write_bytes(b.getvalue())
    tmp.replace(TARGET / f"{name}.wav")


# Slumpen avgör vilka röster som hamnar ihop. De här blandningarna låter som en grupp, andra smälter ihop till en enda röst.
PICKED = {"groan": (2, 5, 6, 10, 12), "groan_big": (1, 3, 4, 5, 11), "lone": (1, 2, 5, 7, 8, 9), "nice": (1, 3, 8, 9, 10), "nice_big": (4, 6, 7, 8, 10), "nod": (1, 2, 4)}


def _make(job):
    name, i = job
    seed = sum(map(ord, name)) * 10 + (PICKED[name][i] if name in PICKED else i)
    rng, b = np.random.default_rng(seed), bank()
    count, rms, f = recipes()[name]
    x = f(b, rng)
    x = level(x if name.startswith("murmur") else ends(room(x, rng)), rms)
    write(name if name.startswith("murmur") else f"{name}_{i + 1}", x)
    return name, i, round(len(x) / RATE, 1)


def build(only=None):
    jobs = [(n, i) for n, (count, *_) in recipes().items() for i in range(count) if only is None or n in only]
    with ProcessPoolExecutor(4) as pool:
        yield from pool.map(_make, jobs)


def main():
    if not any(SOURCE.glob("jubel-*.wav")):
        raise SystemExit("Publikens röster saknas. Kör först: uv run python training/record_crowd.py")
    song = SOURCE / "allsang.mp3"
    if song.exists() and shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(song), "-t", "16", "-af", "loudnorm=I=-20:TP=-3,afade=t=in:d=0.6", "-ar", str(RATE), str(TARGET / "allsang.wav")], check=True)
    for name, i, seconds in build(set(sys.argv[1:]) or None):
        print(name, i + 1, seconds, "s")


if __name__ == "__main__":
    main()
