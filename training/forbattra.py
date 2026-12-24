"""Tränar om igenkänningen på alla sparade kast och byter bara nät om det nya är bättre på osedda kast.

Startas av spelet när det finns nog många nya pilar. För hand:

    uv run --with torch==2.16.0 python training/forbattra.py
"""

import json
import os
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_tip import ROOT, train  # noqa: E402
from dartraknare import larande, tip_net  # noqa: E402
from dartraknare.replay import load, usable  # noqa: E402
from dartraknare.throw_test import Log  # noqa: E402

HALF = 290  # utsnitt runt spetsen som räcker till träningen
STEPS, SEEDS = 1500, 3
LATEST = 600  # så många säkra kast används, de nyaste
WORKERS = 2
STATE = larande.Learning()


def wait():
    """Spelet går före: pausa så länge någon spelar."""
    beat()
    while STATE.playing():
        time.sleep(1)
        beat()


def beat():
    if time.time() - beat.last > 5:
        beat.last = time.time()
        (STATE.folder / "process").touch()


beat.last = 0.0


def make_label(t):
    cv2.setNumThreads(1)
    wait()
    return t["id"], larande.label(t)


def cut(job):
    """Spara utsnitten i en gemensam fil, så att varje process slipper egen kopia i minnet."""
    i, t, tip, path, shape = job
    cv2.setNumThreads(1)
    before, after, _, offset = load(t)
    store = np.memmap(path, np.uint8, "r+", shape=shape)
    p = np.subtract(tip, offset)
    x, y = np.round(p).astype(int) - HALF
    for k, img in enumerate((before, after)):
        img = cv2.copyMakeBorder(img, HALF, HALF, HALF, HALF, cv2.BORDER_REPLICATE)
        store[i, k] = img[y + HALF : y + 3 * HALF, x + HALF : x + 3 * HALF]
    return (p - (x, y)).tolist()


def fit(job):
    """Träna ett nät på raderna `rows` och spara det i `out`."""
    path, shape, meta, rows, seed, steps, out = job
    store = np.memmap(path, np.uint8, "r", shape=shape)
    data = [{"before": store[i, 0], "after": store[i, 1], "tip": np.array(meta[i]["tip"]), "dir": np.array(meta[i]["dir"])} for i in rows]
    np.savez_compressed(out, **{f"0_{k}": v for k, v in train(data, seed, steps, weights=[meta[i]["weight"] for i in rows], wait=wait).items()})


def merge(parts, out):
    """Flera nät i en fil. Igenkänningen använder medelvärdet av dem."""
    np.savez_compressed(out, **{f"{n}_{k}": v for n, p in enumerate(parts) for k, v in tip_net.read(p)[0].items()})


def judge(job):
    t, nets = job
    cv2.setNumThreads(1)
    wait()
    return t["id"], larande.verdict(t, tip_net.read(nets))


def improve():
    start = time.time()
    say = lambda *a: print(f"{time.time() - start:5.0f} s", *a, flush=True)
    throws = usable(Log())
    total = len(throws)
    hand = json.loads((ROOT / "training/tips.json").read_text())
    old = STATE.active
    if old:
        tip_net.use(STATE.folder / old / "nat.npz")
    STATE.write(phase="facit", started=larande.now(), error=None)
    version = time.strftime("v%Y%m%d-%H%M%S")
    work = STATE.folder / "arbete"  # flera hundra MB, så rester efter en avbruten träning tas bort här
    shutil.rmtree(work, ignore_errors=True)
    new = work / version
    new.mkdir(parents=True)
    current = STATE.folder / old / "nat.npz" if old else tip_net.WEIGHTS
    seen = set(json.loads((STATE.folder / old / "kast.json").read_text())) if old else set(hand)
    try:
        with ProcessPoolExecutor(WORKERS, initializer=tip_net.use, initargs=(STATE.folder / old / "nat.npz" if old else None,)) as pool:
            marks = {i: (hand[i]["tip"], hand[i]["direction"], larande.HAND) for i in (t["id"] for t in throws) if i in hand}
            marks |= {i: m for i, m in pool.map(make_label, [t for t in throws if t["id"] not in marks], chunksize=8) if m}
            calm = [t["id"] for t in throws if t["id"] in marks and marks[t["id"]][2] == larande.CONFIDENT]
            keep = marks.keys() - set(calm[:-LATEST])
            chosen = [t for t in throws if t["id"] in keep]
            fixed = sum(marks[t["id"]][2] == larande.CORRECTED for t in chosen)
            say(f"{len(chosen)} kast med känd spets, varav {fixed} rättade")

            shape = (len(chosen), 2, 2 * HALF, 2 * HALF, 3)
            path = work / "utsnitt"
            np.memmap(path, np.uint8, "w+", shape=shape).flush()
            tips = list(pool.map(cut, [(i, t, marks[t["id"]][0], path, shape) for i, t in enumerate(chosen)], chunksize=8))
            meta = [{"tip": p, "dir": marks[t["id"]][1], "weight": marks[t["id"]][2]} for t, p in zip(chosen, tips)]

            STATE.write(phase="träning")
            # Prov: lika starka nya nät, vart och ett utan en fjärdedel av rundorna. Dagens nät har inte sett kasten i `fresh`.
            fresh = [t for t in throws if t["id"] not in seen]
            everything = list(range(len(chosen)))
            rows = lambda k: [i for i in everything if larande.fold_of(chosen[i]["turn"]) != k]
            list(pool.map(fit, [(path, shape, meta, rows(k), 10 * k + s, STEPS, work / f"{k}-{s}.npz") for k in range(larande.FOLDS) for s in range(SEEDS)]))
            for k in range(larande.FOLDS):
                merge([work / f"{k}-{s}.npz" for s in range(SEEDS)], work / f"del{k}.npz")
            say("provnäten tränade")

            STATE.write(phase="prov")
            before = dict(pool.map(judge, [(t, current) for t in fresh], chunksize=8))
            after = dict(pool.map(judge, [(t, work / f"del{larande.fold_of(t['turn'])}.npz") for t in fresh], chunksize=8))
            result = larande.better(before, after)
            say("prov", result)
            if result["passed"]:
                STATE.write(phase="slutträning")
                list(pool.map(fit, [(path, shape, meta, everything, s, STEPS, work / f"{s}.npz") for s in range(SEEDS)]))
                merge([work / f"{s}.npz" for s in range(SEEDS)], new / "nat.npz")
                (new / "kast.json").write_text(json.dumps([t["id"] for t in chosen]))
                say("nytt nät tränat")
        if result["passed"]:
            shutil.copytree(new, STATE.folder / version)
        s = STATE.status()
        run = {"date": larande.now(), "darts": total, "fixed": fixed, "minutes": round((time.time() - start) / 60, 1), "version": version if result["passed"] else None} | result
        change = {"active": version, "history": [*(s.get("history") or []), old]} if result["passed"] and s.get("active") == old else {}
        STATE.write(at=total, phase=None, failed=None, runs=[*(s.get("runs") or []), run][-50:], **change)
        say("nytt nät i bruk" if change else "behåller det gamla nätet")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    STATE.folder.mkdir(parents=True, exist_ok=True)
    if STATE.running():
        sys.exit("En träning pågår redan.")
    pid = STATE.folder / "process"
    pid.write_text(str(os.getpid()))
    try:
        improve()
    except Exception as e:
        traceback.print_exc()
        STATE.write(phase=None, failed=time.time(), error=str(e)[:200])
        sys.exit(1)
    finally:
        pid.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
