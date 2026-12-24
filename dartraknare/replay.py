"""Kör om alla sparade kast med dagens igenkänning och jämför med facit.

    uv run python -m dartraknare.replay
"""

from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from .calibration import Calibration
from .darts import find_in_crop
from .throw_test import THROWS, Log


def load(t):
    before, after = (cv2.imread(str(THROWS / f"{t['id']}-{k}.jpg")) for k in ("before", "after"))
    cal = Calibration(np.array(t["to_image"]), 0.0, tuple(t["size"]), tuple(t["radii"]))
    return before, after, cal, t["box"][:2]


def truth(t):
    return t["truth"] or t["guess"]


def detect(t):
    cv2.setNumThreads(1)
    return find_in_crop(*load(t))


def usable(log):
    return [t for t in log.throws if "box" in t and t["status"] != "false"]


def main():
    throws = usable(Log())
    with ProcessPoolExecutor(4) as pool:
        darts = list(pool.map(detect, throws))
    wrong = [(t, d) for t, d in zip(throws, darts) if (d.field if d else "MISS") != truth(t)]
    for t, d in wrong:
        print(t["id"], "facit", truth(t), "gissning", d and (d.field, d.margin))
    n = len(throws)
    print(f"{n - len(wrong)} av {n} rätt ({100 * (n - len(wrong)) / max(n, 1):.1f} %)")


if __name__ == "__main__":
    main()
