"""Gör zombieljuden av AI-inspelade stön (Gemini): delar upp, sänker tonen och lägger på rum.

    python verktyg/bygg_zombieljud.py MAPP    (filerna heter ston-*.wav, bett-*.wav och dod-*.wav)
"""
import sys
from pathlib import Path

import numpy as np

import bygg_scenljud as b

KINDS = {"ston": ("z_moan", .74, -20, .4), "bett": ("z_bite", .8, -15, .25), "dod": ("z_die", .84, -17, .22)}


def parts(x):
    """Ljuden mellan pauserna."""
    w = int(.05 * b.R)
    on = np.convolve(np.abs(x), np.ones(w) / w, "same") > .02
    edges = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    spans = []
    for i, j in zip(edges[::2], edges[1::2]):
        if spans and i - spans[-1][1] < .3 * b.R:
            spans[-1][1] = j
        else:
            spans.append([i, j])
    return [x[i:j] for i, j in spans if j - i > .25 * b.R]


for kind, (name, pitch, level, wet) in KINDS.items():
    k = 0
    for f in sorted(Path(sys.argv[1]).glob(f"{kind}-*.wav")):
        b.FILES[f.stem] = f
        b.load(f.stem)
        for x in parts(b.CACHE[f.stem] / np.abs(b.CACHE[f.stem]).max()):
            low = [np.interp(np.arange(0, len(x) - 1, pitch * p), np.arange(len(x)), x)[: int(3.2 * b.R)] for p in (1, .94)]
            m = min(map(len, low))
            y = low[0][:m] + .5 * low[1][:m]  # två strupar i en
            y[:400] *= np.linspace(0, 1, 400)
            y[-int(.1 * m):] *= np.linspace(1, 0, int(.1 * m))
            k += 1
            b.save(f"{name}_{k}", b.room(b.mix((0, y, .6)), wet, .9, 3200), level)
            print(f"{name}_{k}", round(m / b.R, 2), "s")
