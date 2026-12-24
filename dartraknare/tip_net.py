"""Litet neuralt nät som pekar ut var längs pilen spetsen går in i tavlan.

Det ser en rätad bildremsa före och efter kastet. Träning: training/train_tip.py.
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

WEIGHTS = Path(__file__).parent / "tip_net.npz"
_active = None  # nät som tränats på egna kast ersätter det medföljande, se larande.py
U0, WIDTH = -44, 224  # steg längs pilen, från framför början till förbi fenan
HEIGHT = 32
CHANNELS = 5
DILATIONS = (1, 2, 4, 8)


def patch(before, after, point, direction, scale=1.0, mirror=False):
    """Remsa (6, HEIGHT, WIDTH) med värden 0-1, först före och sedan efter. `direction` pekar mot fenan."""
    d = np.asarray(direction)
    n = np.array([-d[1], d[0]]) * (-1 if mirror else 1)
    u = (np.arange(WIDTH) + U0) * scale
    v = (np.arange(HEIGHT) - (HEIGHT - 1) / 2) * scale
    g = (np.asarray(point) + u[None, :, None] * d + v[:, None, None] * n).astype(np.float32)
    out = [cv2.remap(i, g[..., 0], g[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for i in (before, after)]
    return np.concatenate([o.transpose(2, 0, 1) for o in out]).astype(np.float32) / 255


def features(p):
    """Kanaler som inte bryr sig så mycket om tavlans färg."""
    b, a = p[:3], p[3:]
    ga, gb = a.mean(0), b.mean(0)
    ratio = np.clip(np.log((ga + 0.06) / (gb + 0.06)), -1.5, 1.5)
    colour = np.clip((a.max(0) - a.min(0)) - (b.max(0) - b.min(0)), -1, 1)
    diff = np.abs(a - b).max(0)
    return np.stack([ga * 2 - 1, gb * 2 - 1, ratio, colour, diff * 2 - 0.5]).astype(np.float32)


def use(path=None):
    """Byt nät. Utan sökväg används det medföljande."""
    global _active
    _active = read(path) if path else None


def saved():
    return _active or read(WEIGHTS)


@lru_cache(4)
def read(path):
    with np.load(path) as f:
        nets = {}
        for k in f.files:
            i, name = k.split("_")
            nets.setdefault(i, {})[name] = f[k]
    return list(nets.values())


def _conv2d(x, w, b):
    x = np.pad(x, ((0, 0), (1, 1), (1, 1)))
    s = np.lib.stride_tricks.sliding_window_view(x, (3, 3), axis=(1, 2))
    return np.tensordot(s, w, axes=([0, 3, 4], [1, 2, 3])).transpose(2, 0, 1) + b[:, None, None]


def _conv1d(x, w, b, dilation):
    r = (w.shape[2] - 1) // 2 * dilation
    x = np.pad(x, ((0, 0), (r, r)))
    s = np.lib.stride_tricks.sliding_window_view(x, 2 * r + 1, axis=1)[..., ::dilation]
    return np.tensordot(s, w, axes=([0, 2], [1, 2])).T + b[:, None]


def logits(x, w):
    for i in range(3):
        x = np.maximum(_conv2d(x, w[f"c{i}w"], w[f"c{i}b"]), 0)
        x = x.reshape(x.shape[0], x.shape[1] // 2, 2, x.shape[2]).max(2)
    x = x.reshape(-1, x.shape[2])
    for i, dil in enumerate(DILATIONS):
        x = np.maximum(_conv1d(x, w[f"d{i}w"], w[f"d{i}b"], dil), 0)
    return (np.tensordot(w["ow"][0, :, 0], x, 1) + w["ob"][0]).ravel()


def chances(before, after, point, direction, nets=None):
    """Sannolikheten för spetsen i varje steg från `point` mot fenan. Resten upp till 1 är "ingen spets"."""
    nets = saved() if nets is None else nets if isinstance(nets, list) else [nets]
    x = features(patch(before, after, np.asarray(point, float), np.asarray(direction, float)))
    p = np.zeros(WIDTH)
    for w in nets:
        q = np.append(logits(x, w), 0.0)  # sista rutan betyder "ingen spets"
        q = np.exp(q - q.max())
        p += q[:-1] / q.sum() / len(nets)
    return p


def find_tip(before, after, point, direction, nets=None):
    """Letar längs pilen från `point` mot fenan. Ger spetsen, osäkerhet i pixlar och hur säkert det är en spets (0-1)."""
    point, d = np.asarray(point, float), np.asarray(direction, float)
    grid = np.arange(WIDTH) + U0
    p = chances(before, after, point, d, nets)
    sure = float(p.sum())
    p /= max(sure, 1e-9)
    top = np.abs(grid - grid[p.argmax()]) <= 4
    u = (grid[top] * p[top]).sum() / p[top].sum()
    # Flera möjliga spetsar längs samma linje gör svaret osäkert.
    return point + d * u, float(np.sqrt((p * (grid - u) ** 2).sum())), sure * float(p[top].sum())
