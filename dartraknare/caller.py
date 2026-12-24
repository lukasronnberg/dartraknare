"""Callerns utrop: vilka som finns, vilken ljudfil som gäller och hur de skapas.

En egen inspelning går före Gemini-rösten, som går före Macens inbyggda röst.

    uv run python -m dartraknare.caller      skapar Gemini-rösten
"""

import argparse
import base64
import getpass
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .game import checkout

FOLDER = Path(__file__).resolve().parent.parent / "ljud"
SOURCES = ("egna", "gemini", "mac")
STAGE = Path(__file__).parent / "scenljud"  # pilar, repriser och spellägen; följer med programmet
TYPES = {".wav": "audio/wav", ".webm": "audio/webm", ".mp4": "audio/mp4", ".ogg": "audio/ogg"}
KEY_FILE = Path(__file__).resolve().parent.parent / ".env"
MODEL = "gemini-3.8-flash-lite-tts"
LISTENER = "gemini-3.8-flash"  # kontrollyssnar på utropen
BATCH = 10  # utrop per anrop, för antalet anrop per dygn är begränsat
VOICE = "Algenib"

# Tolkningar att välja mellan: beskrivning och hur mycket orden dras ut
TAKES = {
    1: ("Kraftfull: full styrka, korta och hårda ord", 0),
    2: ("Utdragen: full styrka, långa vokaler", 3),
    3: ("Maximal: vrålar och drar ut så långt det går", 6),
}
SAMPLES = ("score_140", "score_100", "score_57", "leg")

ONES = [""] + ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
               "seventeen eighteen nineteen").split()
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(n):
    if n >= 100:
        return "one hundred" + (f" and {words(n - 100)}" if n > 100 else "")
    if n >= 20:
        return TENS[n // 10] + (f"-{ONES[n % 10]}" if n % 10 else "")
    return ONES[n]


def _sums():
    one = {0, 25, 50} | {n * k for n in range(1, 21) for k in (1, 2, 3)}
    two = {a + b for a in one for b in one}
    return sorted({a + b for a in two for b in one} - {0})


# Vokalen som dras ut i varje ord, som (före, vokal, efter)
STRETCH = {
    "hundred": ("h", "u", "ndred"), "twenty": ("tw", "e", "nty"), "thirty": ("th", "i", "rty"), "forty": ("f", "o", "rty"),
    "fifty": ("f", "i", "fty"), "sixty": ("s", "i", "xty"), "seventy": ("s", "e", "venty"), "eighty": ("", "e", "ighty"),
    "ninety": ("n", "i", "nety"), "two": ("t", "o", "o"), "three": ("thr", "e", "e"), "four": ("f", "o", "ur"),
    "five": ("f", "i", "ve"), "six": ("s", "i", "x"), "seven": ("s", "e", "ven"), "eight": ("", "e", "ight"), "nine": ("n", "i", "ne"),
    "ten": ("t", "e", "n"), "eleven": ("el", "e", "ven"), "twelve": ("tw", "e", "lve"), "thirteen": ("thirt", "e", "en"),
    "fourteen": ("fourt", "e", "en"), "fifteen": ("fift", "e", "en"), "sixteen": ("sixt", "e", "en"), "seventeen": ("sevent", "e", "en"),
    "eighteen": ("eight", "e", "en"), "nineteen": ("ninet", "e", "en"), "game": ("g", "a", "me"),
}


def stretch(text, extra, every=False):
    """Drar ut vokalen i sista ordet, eller i alla ord som går."""
    words_ = re.split(r"([ -])", text)
    able = [i for i, w in enumerate(words_) if w.strip(".!,").lower() in STRETCH]
    for i in able if every else able[-1:]:
        core = words_[i].strip(".!,")
        a, v, b = STRETCH[core.lower()]
        longer = a + v * (1 + extra) + b
        words_[i] = words_[i].replace(core, longer.capitalize() if core[0].isupper() else longer)
    return "".join(words_)


def script(key, take):
    """Text och regi för ett utrop i den valda tolkningen."""
    text = CALLS[key]
    extra = TAKES[take][1]
    kind, _, number = key.partition("_")
    score = int(number) if kind == "score" else None
    voice = "British darts announcer, "
    if kind == "require":
        return text, voice + "deep, powerful and tense, speaking slowly, projecting to a silent arena"
    if score == 0:
        return text, voice + "loud, blunt and disappointed"
    breath = ", in one single unbroken breath, all words sliding together with no gaps"
    if score == 180:
        return ("Oooooone hundred'n eiiiiiightyyy!", "ecstatic arena roar" + breath + ", sustained like singing one long note")
    slow = ", very slow, stretching every vowel" if extra else ", hard and punchy"
    if score is None or score >= 140:
        force = "roaring at the top of his lungs, ecstatic" if take == 3 else "shouting at full power, ecstatic"
        return stretch(text, extra, every=True), voice + force + slow + breath
    if score >= 100:
        return stretch(text, extra, every=True), voice + "shouting loudly and proudly" + slow + breath
    return stretch(text, extra // 2).replace(".", "!"), voice + "shouting with a powerful chest voice" + (", drawing out the last word" if extra else ", hard and punchy")


def _calls():
    out = {f"score_{n}": words(n).capitalize() + ("!" if n >= 100 else ".") for n in _sums()}
    out |= {f"require_{n}": f"You require {words(n)}." for n in range(2, 171) if checkout(n)}
    out |= {"score_0": "No score.", "game_on": "Game on!", "leg": "Game shot! And the leg!", "set": "Game shot! And the set!",
            "match": "Game shot! And the match!"}
    return out


CALLS = _calls()  # nyckel -> text


def find(key, folder=FOLDER):
    """Filen som ska spelas och varifrån den kommer."""
    if key in CALLS:
        for source in SOURCES:
            for ext in TYPES:
                f = folder / source / f"{key}{ext}"
                if f.exists():
                    return f, source
    for source, place in (("publik", folder / "publik"), ("scenljud", STAGE), ("effekter", folder / "effekter")):
        f = place / f"{key}.wav"
        if f.exists():
            return f, source
    return None, None


# Utan arenaklippen (de följer inte med på GitHub) tar den AI-gjorda publiken deras plats
STAND_IN = {"a_cheer": "cheer", "a_roar": "roar", "a_sing": "allsang"}


def crowd_sounds(folder=FOLDER):
    """Publikens ljud: namn -> varianter."""
    out = variants(folder / "publik")
    for clip, stand_in in STAND_IN.items():
        if clip not in out and stand_in in out:
            out[clip] = out[stand_in]
    return out


def variants(folder):
    out = {}
    for f in sorted(folder.glob("*.wav")):
        name, _, n = f.stem.rpartition("_")
        out.setdefault(name if n.isdigit() else f.stem, []).append(f.stem)
    return out


def catalogue(folder=FOLDER):
    out = {}
    for key, text in CALLS.items():
        f, source = find(key, folder)
        out[key] = {"text": text, "source": source, "v": int(f.stat().st_mtime * 10) if f else 0}
    return out


def record(key, data, mime, folder=FOLDER):
    ext = next((e for e, m in TYPES.items() if mime.startswith(m)), None)
    if key not in CALLS or ext is None or not data:
        return False
    forget(key, folder)
    (folder / "egna").mkdir(parents=True, exist_ok=True)
    (folder / "egna" / f"{key}{ext}").write_bytes(data)
    return True


def forget(key, folder=FOLDER):
    if key not in CALLS:
        return False
    for ext in TYPES:
        (folder / "egna" / f"{key}{ext}").unlink(missing_ok=True)
    return True


# --- Macens röst, så att spelet låter direkt


def make_mac(folder=FOLDER):
    out = folder / "mac"
    out.mkdir(parents=True, exist_ok=True)

    def one(item):
        key, text = item
        f, tmp = out / f"{key}.wav", out / f"{key}.tmp.wav"
        if f.exists():
            return
        rate = "135" if key in ("score_180", "leg", "set", "match") else "165"
        done = subprocess.run(["say", "-v", "Daniel", "-r", rate, "-o", str(tmp), "--data-format=LEI16@24000", text], capture_output=True)
        if done.returncode == 0:
            tmp.replace(f)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, CALLS.items()))


def make_mac_in_background():
    threading.Thread(target=make_mac, daemon=True).start()


# --- Gemini-rösten


class ApiError(Exception):
    pass


def synthesize(text, style, voice, key):
    """Ett utrop som wav-data."""
    if MODEL.startswith("gemini-3.8"):
        content = {"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": style}]}
    else:  # äldre modeller tar regin i texten och stakar sig på paustaggen
        lines = "\n\n".join(text.split(" <long pause> "))
        content = {"type": "text", "text": f"Style: {style}. Leave two seconds of silence between the lines. Read only these lines aloud:\n\n{lines}"}
    body = {
        "model": MODEL,
        "input": [{"type": "user_input", "content": [content]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions", json.dumps(body).encode(),
        {"x-goog-api-key": key, "Content-Type": "application/json"})
    for attempt in range(7):
        try:
            with urllib.request.urlopen(request, timeout=90) as r:
                answer = json.load(r)
            parts = [c for s in answer.get("steps", []) if s.get("type") == "model_output" for c in s.get("content", [])]
            data = [c["data"] for c in parts if c.get("type") == "audio"]
            if data:
                sound = base64.b64decode(data[-1])
                # Äldre modeller ger råa 16-bitars prov i 24 kHz
                return sound if sound[:4] == b"RIFF" else to_wav(np.frombuffer(sound[: len(sound) // 2 * 2], "<i2") / 32768, 24000)
            problem = "svaret innehöll inget ljud"
        except urllib.error.HTTPError as e:
            problem = f"{e.code}: {e.read().decode(errors='replace')[:300]}"
            if e.code not in (429, 500, 502, 503, 504) or "per day" in problem:
                raise ApiError(problem) from None  # dygnsgränsen går inte att vänta ut
        except (urllib.error.URLError, TimeoutError) as e:
            problem = str(e)
        time.sleep(min(60, 3 * 2**attempt))
    raise ApiError(problem)


def _loudness(key):
    """Önskad ljudnivå, så att stora poäng låter större."""
    kind, _, number = key.partition("_")
    if kind == "require":
        return 0.17
    n = int(number) if kind == "score" else 180
    return 0.30 if n >= 140 else 0.26 if n >= 100 else 0.21


def _join(a, b, rate):
    k = min(len(a), len(b), rate // 100)
    if k < 2:
        return np.concatenate([a, b])
    w = np.linspace(0, 1, k)
    return np.concatenate([a[:-k], a[-k:] * (1 - w) + b[:k] * w, b[k:]])


def glide(x, rate, keep=0.012):
    """Kortar glappen mellan orden, så att ropet låter som ett enda andetag."""
    hop = rate // 200
    e = np.array([np.sqrt((x[max(0, i * hop - hop): (i + 2) * hop] ** 2).mean()) for i in range(len(x) // hop)])
    db = 20 * np.log10(e / np.percentile(e, 95) + 1e-6)
    active, low = np.flatnonzero(db > -20), db < -13
    out, i = x[:0], active[0]
    start, last = i, active[-1]
    while i <= last:
        j = i
        while j <= last and low[j]:
            j += 1
        if (j - i) * hop > 2 * keep * rate and j <= last:
            out = _join(out, x[start * hop: i * hop + int(keep * rate)], rate)
            start = j - max(1, int(keep * rate / hop))
        i = max(j, i + 1)
    return _join(out, x[start * hop:], rate)


def punch(data, key):
    """Klipper tystnad och ger rösten tryck: mer bröst och närvaro, jämnare nivå och lite arenaklang."""
    with wave.open(io.BytesIO(data)) as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ApiError("ljudet har ett oväntat format")
    x = np.frombuffer(raw, np.int16).reshape(-1, channels).mean(1) / 32768
    loud = np.flatnonzero(np.abs(x) > 0.02)
    if len(loud) == 0:
        raise ApiError("ljudet var tyst")
    x = x[max(0, loud[0] - rate // 50): loud[-1] + rate // 10]
    x = x / np.abs(x).max()
    if key.startswith("score_") and int(key[6:]) >= 100:
        x = glide(x, rate)

    def shape(sig, gain):
        n = len(sig) + rate // 4
        f = np.fft.rfftfreq(n, 1 / rate)
        return np.fft.irfft(np.fft.rfft(sig, n) * gain(f), n)[: len(sig)]

    bump = lambda f, mid, octaves, db: 10 ** (db / 20 * np.exp(-((np.log2(np.maximum(f, 1) / mid) / octaves) ** 2)))
    x = shape(x, lambda f: bump(f, 190, 0.8, 3) * bump(f, 2900, 0.9, 5) / np.sqrt(1 + (75 / np.maximum(f, 1)) ** 6))
    window = np.hanning(rate // 40)
    level = np.sqrt(np.convolve(x**2, window / window.sum(), "same")) + 1e-6
    target = np.sqrt((x**2).mean())
    x = x * np.minimum((np.maximum(level, 0.12 * target) / target) ** -0.6, 3)  # svaga partier lyfts, starka hålls tillbaka
    rng = np.random.default_rng(1)
    t = np.arange(int(0.9 * rate)) / rate
    tail = rng.normal(size=len(t)) * np.exp(-6 * t) * (t > 0.025)
    n = len(x) + len(t)
    wet = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(tail, n), n)
    wet *= 0.16 * np.sqrt((x**2).mean()) / np.sqrt((wet**2).mean())
    x = np.pad(x, (0, len(t))) + wet
    active = np.sqrt((x[: n - len(t)] ** 2).mean())
    want = _loudness(key)
    x = x * want / active
    for _ in range(4):  # mjuk mättnad sänker nivån lite, så justera efteråt
        y = np.tanh(x * 1.15) / np.tanh(1.15) * 0.97
        x = x * want / np.sqrt((y[: n - len(t)] ** 2).mean())
    x = np.tanh(x * 1.15) / np.tanh(1.15) * 0.97
    x[-rate // 5:] *= np.linspace(1, 0, rate // 5)
    return to_wav(x, rate)


def to_wav(x, rate):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return out.getvalue()


def _create(key, take, voice, api_key, folder):
    """Skapar ett utrop. Originalet sparas, så att ljudet kan bearbetas om utan kostnad."""
    text, style = script(key, take)
    mark = hashlib.sha256(f"{text}|{style}".encode()).hexdigest()[:8]
    raw = folder / "original" / f"{voice}-{key}-{mark}.wav"
    if not raw.exists():
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(synthesize(text, style, voice, api_key))
    return punch(raw.read_bytes(), key)


def save_key():
    """Frågar efter nyckeln dolt och sparar den i .env, som bara du kan läsa."""
    key = getpass.getpass("Klistra in din Gemini-nyckel och tryck Enter (den syns inte): ").strip().strip("\"'")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{20,}", key):
        raise SystemExit("Det där ser inte ut som en API-nyckel. Inget sparades, försök igen.")
    lines = KEY_FILE.read_text().splitlines() if KEY_FILE.exists() else []
    lines = [r for r in lines if not r.startswith("GEMINI_API_KEY=")] + [f"GEMINI_API_KEY={key}"]
    KEY_FILE.touch(mode=0o600)
    KEY_FILE.chmod(0o600)
    KEY_FILE.write_text("\n".join(lines) + "\n")
    print("Nyckeln är sparad i .env. Du kan stänga fönstret.")


def load_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    for line in KEY_FILE.read_text().splitlines() if KEY_FILE.exists() else []:
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("Ingen nyckel hittades. Kör först: open nyckel.command")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--voice", default=VOICE)
    p.add_argument("--again", action="store_true", help="välj tolkning på nytt")
    p.add_argument("--save-key", action="store_true", help="spara Gemini-nyckeln i .env")
    p.add_argument("--samples", action="store_true", help="skapa bara proven")
    p.add_argument("--take", type=int, choices=list(TAKES), help="välj tolkning utan att lyssna")
    a = p.parse_args()
    if a.save_key:
        return save_key()
    folder = FOLDER / "gemini"
    folder.mkdir(parents=True, exist_ok=True)
    api_key = load_key()
    chosen = folder / "val.json"
    try:
        if a.samples:
            _samples(folder, a.voice, api_key)
            return None
        choice = json.loads(chosen.read_text()) if chosen.exists() and not (a.again or a.take) else None
        if choice:
            print(f"Fortsätter med rösten {choice['voice']}, tolkning {choice['take']}.")
        else:
            choice = {"voice": a.voice, "take": a.take or _choose(folder, a.voice, api_key)}
            for f in folder.glob("*.wav"):  # utrop från en tidigare tolkning, originalen finns kvar
                if f.stem in CALLS:
                    f.unlink()
            chosen.write_text(json.dumps(choice))
        _create_all(folder, choice, api_key)
    except ApiError as e:
        raise SystemExit(f"\nGemini svarade med ett fel. {e}")
    except KeyboardInterrupt:
        raise SystemExit("\nAvbrutet. Starta igen för att fortsätta.")


def split(x, rate, count):
    """Delar en inspelning vid pauserna mellan utropen. None om det är oklart var de går."""
    hop = rate // 100
    e = np.array([np.sqrt((x[i: i + 2 * hop] ** 2).mean()) for i in range(0, len(x) - 2 * hop, hop)])
    loud = e > 0.03 * np.percentile(e, 98)
    on = np.flatnonzero(loud)
    if len(on) == 0:
        return None
    pauses, i = [], on[0]
    while i <= on[-1]:
        j = i
        while j <= on[-1] and not loud[j]:
            j += 1
        if j > i:
            pauses.append((j - i, i, j))
        i = max(j, i + 1)
    pauses.sort(reverse=True)
    if len(pauses) < count - 1 or (count > 1 and pauses[count - 2][0] < 25):
        return None
    if len(pauses) >= count and count > 1 and pauses[count - 1][0] > 0.75 * pauses[count - 2][0]:
        return None
    cuts = sorted(pauses[: count - 1], key=lambda p: p[1])
    starts, ends = [on[0]] + [j for _, _, j in cuts], [i for _, i, _ in cuts] + [on[-1]]
    return [x[max(0, a - 3) * hop: (b + 8) * hop] for a, b in zip(starts, ends)]


def _plain(text):
    return re.sub(r"[^a-z]+", " ", text.lower()).strip()


def heard(data, count, api_key):
    """Vad en språkmodell hör i inspelningen, ett utrop per rad."""
    prompt = f"Transcribe this darts caller. There are about {count} separate announcements. Write every number in words, never digits. Return a JSON array of strings, one per announcement, in order."
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(data).decode()}}, {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"}}
    request = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{LISTENER}:generateContent",
                                     json.dumps(body).encode(), {"x-goog-api-key": api_key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=90) as r:
        answer = json.load(r)
    return [_plain(str(t)) for t in json.loads(answer["candidates"][0]["content"]["parts"][-1]["text"])]


def _create_batch(keys, choice, api_key, folder):
    """Skapar flera utrop i ett anrop. Ger de som blev rätt."""
    texts, style = [script(k, choice["take"])[0] for k in keys], script(keys[0], choice["take"])[1]
    data = synthesize(" <long pause> ".join(texts), style + ". Pause for two seconds between each announcement", choice["voice"], api_key)
    raw = folder / "original" / f"grupp-{keys[0]}-{len(keys)}-{int(time.time())}.wav"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(data)
    with wave.open(io.BytesIO(data)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
    said = heard(data, len(keys), api_key)
    # Ibland slutar modellen i förtid. Då räddas de utrop som kom med.
    parts = split(x, rate, len(said)) if 0 < len(said) <= len(keys) else None
    if parts is None:
        return []
    good = []
    for key, part, words_ in zip(keys, parts, said):
        if words_ == _plain(CALLS[key]):
            (folder / f"{key}.wav").write_bytes(punch(to_wav(part, rate), key))
            good.append(key)
    return good


def _create_all(folder, choice, api_key):
    todo = [k for k in CALLS if not (folder / f"{k}.wav").exists()]
    total = len(todo)
    print(f"Skapar {total} utrop. Du kan avbryta med Ctrl+C och fortsätta senare.")
    for size in (BATCH, BATCH // 2, 2):
        groups = {}
        for k in todo:
            groups.setdefault(script(k, choice["take"])[1], []).append(k)
        batches = [g[i: i + size] for g in groups.values() for i in range(0, len(g), size)]
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(_create_batch, b, choice, api_key, folder) for b in batches]
            try:
                for job in jobs:
                    try:
                        job.result()
                    except (ApiError, urllib.error.URLError, ValueError, KeyError) as e:
                        print("  ett anrop misslyckades:", str(e)[:200], flush=True)
                    todo = [k for k in todo if not (folder / f"{k}.wav").exists()]
                    print(f"{total - len(todo)} av {total}", flush=True)
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        if not todo:
            print("Klart! Ladda om spelet i webbläsaren så hörs den nya rösten.")
            return
    print(f"{len(todo)} utrop saknas, till exempel {todo[0]}. Starta igen för att försöka på nytt.")


def _samples(folder, voice, api_key):
    print(f"Skapar prov med rösten {voice}: 140, 100, 57 och Game shot i tre tolkningar ...")
    with ThreadPoolExecutor(4) as pool:
        made = {(t, k): pool.submit(_create, k, t, voice, api_key, folder) for t in TAKES for k in SAMPLES}
        clips = {}
        for (t, k), job in made.items():
            f = folder / f"prov-{t}-{k}.wav"
            f.write_bytes(job.result())
            clips.setdefault(t, []).append(f)
    return clips


def _choose(folder, voice, api_key):
    clips = _samples(folder, voice, api_key)
    play = list(TAKES)
    while True:
        for t in play:
            print(f"  {t}. {TAKES[t][0]}")
            for f in clips[t]:
                subprocess.run(["afplay", str(f)])
        answer = input("Vilken vill du ha? Skriv 1, 2 eller 3. h = hör alla igen, h2 = hör bara tvåan, q = avbryt: ").strip().lower()
        play = []
        if answer in ("1", "2", "3"):
            return int(answer)
        if answer == "q":
            raise SystemExit("Inget sparat val. Berätta gärna vad du vill ändra i rösten.")
        if answer == "h":
            play = list(TAKES)
        elif answer in ("h1", "h2", "h3"):
            play = [int(answer[1])]


if __name__ == "__main__":
    sys.exit(main())
