"""Gör korta zombieläten av paketet Zombies Sound Pack (CC0): trimmar, jämnar ut nivån och lägger på rum.

    python verktyg/bygg_zombierop.py MAPP    (zombie-1.wav till zombie-24.wav)
"""
import sys
from pathlib import Path

import bygg_scenljud as b

# sort: (nivå i dB, rum, första lediga numret, inspelningar)
KINDS = {"z_moan": (-20, .4, 20, (1, 2, 3, 4, 8, 16, 17, 18, 19, 20, 21)), "z_snarl": (-17, .25, 1, (6, 9, 10, 14, 15, 22, 23)),
         "z_bite": (-15, .25, 20, (5, 12)), "z_die": (-17, .22, 20, (7, 11, 13, 24))}
for name, (level, wet, first, numbers) in KINDS.items():
    for k, n in enumerate(numbers, first):
        key = f"zombie-{n}"
        b.FILES[key] = Path(sys.argv[1]) / f"{key}.wav"
        b.save(f"{name}_{k}", b.room(b.mix((0, b.load(key, .9), .7)), wet, .9, 3200), level)
