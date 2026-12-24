"""Skapar träffljuden. De är syntetiserade, så inga inspelningar behövs."""

import numpy as np

from .caller import FOLDER, to_wav

RATE = 32000
VERSION = "2"


def _t(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def _band(x, low, high):
    """Mjukt bandpassfilter."""
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    gain = 1 / (1 + (low / np.maximum(f, 1)) ** 6) / (1 + (f / high) ** 6)
    return np.fft.irfft(np.fft.rfft(x) * np.sqrt(gain), len(x))


def _tone(freq, seconds, decay, partials):
    t = _t(seconds)
    x = sum(a * np.sin(2 * np.pi * freq * m * t) * np.exp(-decay * m**0.7 * t) for m, a in partials)
    return x * np.minimum(1, t / 0.002)


def _mix(*parts):
    n = max(int(at * RATE) + len(x) for at, x in parts)
    out = np.zeros(n)
    for at, x in parts:
        i = int(at * RATE)
        out[i: i + len(x)] += x
    return out


def _thud(rng, low=95, bright=1800):
    t = _t(0.22)
    body = np.sin(2 * np.pi * (low * t - 30 * t**2)) * np.exp(-26 * t)
    return body + 0.5 * _band(rng.normal(size=len(t)), 300, bright) * np.exp(-90 * t)


def _level(x, peak):
    return x * peak / np.abs(x).max()


def build():
    rng = np.random.default_rng(501)
    bell = ((1, 1), (2.76, 0.5), (5.4, 0.25))
    wood = ((1, 1), (2.4, 0.3))
    out = {
        "hit_single": (_thud(rng), 0.45),
        "hit_double": (_mix((0, _thud(rng)), (0.05, 0.5 * _tone(660, 0.5, 9, wood)), (0.16, 0.5 * _tone(660, 0.5, 9, wood))), 0.55),
        "hit_treble": (_mix((0, _thud(rng, 85)), (0.04, 0.35 * _tone(523, 0.8, 6, bell)), (0.12, 0.35 * _tone(659, 0.8, 6, bell)),
                            (0.2, 0.45 * _tone(784, 1.0, 5, bell))), 0.6),
        "hit_bull": (_mix((0, _thud(rng, 70)), (0.03, 0.9 * _tone(196, 1.8, 2.4, bell)), (0.03, 0.4 * _tone(392, 1.5, 3, bell))), 0.7),
        "miss": (_thud(rng, 60, 500), 0.4),
        "tick": (_tone(1250, 0.12, 40, wood), 0.25),
        "heartbeat": (_mix((0, _tone(52, 0.35, 14, ((1, 1), (2, 0.4)))), (0.28, 0.7 * _tone(48, 0.35, 14, ((1, 1), (2, 0.4))))), 0.6),
    }
    return {k: _level(x, peak) for k, (x, peak) in out.items()}


def ensure(folder=FOLDER):
    d = folder / "effekter"
    stamp = d / "version.txt"
    if stamp.exists() and stamp.read_text() == VERSION:
        return
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.wav"):
        old.unlink()
    for name, x in build().items():
        (d / f"{name}.wav").write_bytes(to_wav(x, RATE))
    stamp.write_text(VERSION)
