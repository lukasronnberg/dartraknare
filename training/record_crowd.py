"""Hämtar publikens röster från Gemini: 16 personer som jublar, stönar och småpratar.

    uv run python training/record_crowd.py
"""

import base64
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dartraknare import caller  # noqa: E402

OUT = caller.FOLDER / "publik" / "original"
MEN = ["Puck", "Charon", "Fenrir", "Orus", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Alnilam", "Zubenelgenubi", "Sadachbia"]
WOMEN = ["Zephyr", "Kore", "Leda", "Laomedeia", "Pulcherrima"]
P = " <long pause> "
MOODS = {
    "jubel": (P.join(["Yeeeeeeah!", "Wooooooooo!", "Come ooooon!", "Get iiiiin!", "Waaaaaaay!", "Yes! Yes! Yes!", "Aaaaaaaah!"]),
              "drunk British darts fan in a rowdy crowd, screaming with joy at the top of the lungs, holding the notes long"),
    "ston": (P.join(["Ohhhhhhhh!", "Awwwwwww!", "Nooooooo!", "Oooooooooh!", "Ahhhh, so close!", "Uuuuuugh!"]),
             "British darts fan in a crowd, loud groan of agony after a near miss, falling pitch, holding the notes long"),
    "spanning": (P.join(["Ooooooooooooooh!", "Go on!", "Shhhhhhh!", "Ooooooooh!", "Come on then!", "Hahahahaha!", "Hahaha, bed and breakfast!"]),
                 "British darts fan in a crowd, nervous excitement, rising pitch"),
    "skratt": (P.join(["Ahahahahahaha!", "Hahahahaha! Oh dear!", "Hahahahahahahaha!", "Wahahahahaha!"]),
               "British pub regular bursting out in a big loud belly laugh with friends, roaring with laughter"),
}
TALK = [
    "Did you see that last leg? Unbelievable, honestly. He was miles behind and then he just, bang, bang, bang. I said to Dave, I said, he's going to do it. Whose round is it, anyway? I'll have a lager, cheers. No, no, two lagers. And some crisps if they've got them.",
    "I've been coming here every year since I was twenty. Never seen it this loud. My brother's dressed as a traffic cone over there, look. Yeah, that one. He can't sit down, poor lad. Right, come on, he needs a big one here. He's due one, isn't he?",
    "So I told her, I'm not missing the darts for a wedding. She didn't laugh. Anyway, what's the score? Two one? Oh, that's tight. That's really tight. Pass us that jug, will you? Careful, careful, you're spilling it all over the place, mate.",
    "He always goes for the nineteens when he's nervous. You watch. There, told you. Every single time. What a player though, what a player. Are we getting chips after this? I'm absolutely starving. There's a good place just down the hill, near the station.",
]


def talk(i):
    return TALK[i % len(TALK)], "chatting casually with a friend in a noisy pub, raised voice, lively British accent"


def music(name, prompt, key):
    f = OUT / f"{name}.mp3"
    if f.exists():
        return name, "finns"
    body = json.dumps({"model": "lyria-3-clip-preview", "input": prompt}).encode()
    rq = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions", body, {"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(rq, timeout=180))
    except urllib.error.HTTPError as e:
        return name, f"{e.code} {e.read().decode()[:200]}"
    data = [c["data"] for s in r.get("steps", []) for c in s.get("content", []) if c.get("type") == "audio"]
    if not data:
        return name, "inget ljud"
    f.write_bytes(base64.b64decode(data[-1]))
    return name, "klar"


MUSIC = {
    "allsang": "Live field recording of a packed British darts arena, thousands of fans singing together a simple original wordless terrace chant, 'oh oh oh oh', "
               "a cappella, rough unison male and female voices, stomping and clapping on the beat, big hall reverb, no instruments, no lead singer.",
    "intro": "High energy original walk-on anthem for a darts player, punchy drums, distorted synth brass riff, crowd shouting 'hey' on the beat, instrumental, instantly starts at full power, 140 bpm.",
}


def voice(job):
    who, i, mood = job
    f = OUT / f"{mood}-{who}.wav"
    if f.exists():
        return f.name, "finns"
    text, style = talk(i) if mood == "prat" else MOODS[mood]
    try:
        f.write_bytes(caller.synthesize(text, style, who, KEY))
        return f.name, "klar"
    except caller.ApiError as e:
        return f.name, str(e)[:200]


if __name__ == "__main__":
    KEY = caller.load_key()
    caller.MODEL = "gemini-3.8-flash-lite-tts"
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.time()
    with ThreadPoolExecutor(5) as pool:
        songs = [pool.submit(music, n, p, KEY) for n, p in MUSIC.items()]
        jobs = [(w, i, m) for m in (*MOODS, "prat") for i, w in enumerate(MEN + WOMEN)]
        for name, result in [*pool.map(voice, jobs), *(s.result() for s in songs)]:
            print(round(time.time() - start), name, result, flush=True)
