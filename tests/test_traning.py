import json
import random

from dartraknare import traning
from dartraknare.calibration import score_at
from dartraknare.ovningar import EXERCISES, Run
from dartraknare.profiles import Store
from dartraknare.stats import centre
from dartraknare.traning import Training, coach, skills


class Memory:
    def __init__(self):
        self.trainings = {}

    def trainings_of(self, name):
        return [t for _, t in sorted(self.trainings.items()) if t["name"] == name]

    def save(self, data):
        self.trainings[data["id"]] = json.loads(json.dumps(data))


def kast(aim, rng, sigma, bx=0, by=0):
    x, y = map(float, centre(aim))
    x, y = x + rng.gauss(bx, sigma), y + rng.gauss(by, sigma)
    return score_at(x, y), [x, y]


def spela(t, rng, sigma):
    """Spela klart passet."""
    k = 0
    while t.data["phase"] != "klart":
        if t.data["phase"] != "kast":
            t.go()
            continue
        field, mm = kast(t._run()[0].aim, rng, sigma)
        k += 1
        assert t.add(f"{t.data['at']}-{k}-{rng.random()}", field, mm)
    return t


def start(store, sigma, rng, id="0000"):
    t = spela(Training.new(store, "a", id, "d"), rng, sigma)
    store.save(t.data)
    return t


def kalibrerad(sigma=26, seed=1):
    store = Memory()
    start(store, sigma, random.Random(seed))
    return store


def test_start_och_pass():
    store = Memory()
    t = Training.new(store, "a", "0000", "d")
    assert t.data["kind"] == "start" and [b["exercise"] for b in t.data["blocks"]] == ["kalibrering"]
    assert t.add("1", "T20") is None and t.view()["block"]["goal"] is None
    start(store, 26, random.Random(1))
    assert all(k["stage"] in (4, 5, 6) for k in skills(store, "a"))
    t = Training.new(store, "a", "0001", "d", camera=False)
    plan = [b["exercise"] for b in t.data["blocks"]]
    assert t.data["kind"] == "pass" and len(plan) == 4 and "grupp" not in plan
    assert 45 <= sum(EXERCISES[e]["count"] for e in plan) <= 60
    assert plan[-1] in ("dubbel", "utgang")
    assert [b["exercise"] for b in Training.new(store, "a", "2", "d", focus="bull").data["blocks"]].count("bull") == 2


def test_hela_passet_och_vyn():
    store = kalibrerad()
    t = spela(Training.new(store, "a", "0001", "d"), random.Random(2), 26)
    v = t.view()
    assert v["phase"] == "klart" and v["summary"]["darts"] == 60 and v["step"] == v["steps"] == 4
    assert all(p["state"] == "klar" and p["passed"] is not None for p in v["plan"])
    assert v["block"]["result"]["facts"] and v["summary"]["next"]["title"]
    assert all({"stage", "from", "share", "n", "trend"} <= k.keys() for k in v["summary"]["skills"])
    json.dumps(v)


def test_ratta_angra_och_tom_tavla():
    t = Training.new(kalibrerad(), "a", "0001", "d")
    t.go()
    t.close_round()  # tom tavla
    assert t.block["darts"] == [] and not t.undo()
    for thrown in (1, 2, 3):
        for i in range(thrown):
            t.add(f"{thrown}{i}", "S20", [0, -134])
        t.close_round()
        t.close_round()
        v = t.view()["block"]
        assert v["n"] == 3 * thrown and v["turn"] == [] and v["rest"] == 3 and v["closed"]
    assert [d["field"] for d in t.block["darts"][1:3]] == ["MISS", "MISS"]
    while t.data["phase"] == "kast":
        t.add(str(random.random()), "S20")
    assert t.data["phase"] == "resultat" and t.add("z", "S20") is None and t.view()["block"]["result"]
    assert t.undo() and t.data["phase"] == "kast" and t.view()["block"]["rest"] == 1
    r = t.add("y", "T20")
    assert r["done"] and r["round_done"] and r["passed"] is not None
    before = t.view()["block"]["score"]
    assert t.correct("y", "MISS") and t.view()["block"]["score"] < before
    assert t.correct("y", "FALSE") and t.data["phase"] == "kast" and t.view()["block"]["n"] == 14
    assert not t.correct("finns inte", "S1") and not t.correct("10", "S99")


def test_hoppa_och_ladda():
    store = kalibrerad()
    t = Training.new(store, "a", "0001", "d")
    for phase in ("intro", "kast", "resultat", "klart"):
        if phase == "kast":
            t.go()
            t.add("1", "S20")
        elif phase == "resultat":
            while t.data["phase"] == "kast":
                t.add(str(random.random()), "S20")
        elif phase == "klart":
            while t.data["phase"] != "klart":
                assert t.skip()
        assert t.data["phase"] == phase
        assert Training.load(store, t.data).view() == t.view()
    assert not t.skip() and not t.go() and not t.undo() and t.view()["summary"]


def test_trasiga_pass_kraschar_inte():
    store = kalibrerad()
    broken = [
        {}, {"id": "9", "name": "a", "blocks": []}, {"id": "9", "name": "a", "blocks": None, "at": 7},
        {"id": "9", "name": "a", "phase": "kast", "radii": [1], "blocks": [None, {"exercise": "okänd"}, {"exercise": "bull"},
                                                           {"exercise": "grupp", "stage": 99, "darts": [None, {}, {"field": "S20", "mm": "x"}]}]}]
    for n, data in enumerate(broken):
        t = Training.load(store, data)
        t.view(), t.close_round(), t.go(), t.add("1", "S20"), t.view(), t.skip(), t.view()
        store.save({**data, "id": f"z{n}", "name": "a"})
    skills(store, "a")
    Training.new(store, "a", "zz", "d").view()
    rng, t = random.Random(3), Training.new(store, "a", "zzz", "d")
    for i in range(600):  # slumpade knapptryck
        op = rng.choice(("add",) * 8 + ("correct", "undo", "close_round", "go", "go", "skip"))
        ids = [d["id"] for d in t.block["darts"]] or ["-"]
        if op == "add":
            t.add(str(i), rng.choice(("S20", "T20", "D16", "MISS", "BULL", "S1")), rng.choice((None, [3, -100])))
        elif op == "correct":
            t.correct(rng.choice(ids), rng.choice(("FALSE", "S5", "D20")))
        else:
            getattr(t, op)()
        t.view()
        if t.data["phase"] == "klart":
            t = Training.new(store, "a", f"zzz{i}", "d")


def test_tom_profil_i_butiken(tmp_path):
    store = Store(tmp_path)
    t = Training.new(store, "a", "0001", "d")
    t.go()
    t.add("1", "S20")
    store.save_training(t.data)
    store.remove("a")
    assert skills(store, "a")[0]["stage"] is None


def andel_drag(sigma, bx, n=200, manual=False):
    """Andel simulerade pass där coachen säger något om sidan: (åt höger, åt vänster, högt eller lågt)."""
    rng, store = random.Random(7), kalibrerad(sigma, 99)
    plans = [Training.new(store, "a", f"p{i}", "d").data["blocks"] for i in range(4)]
    found = [0, 0, 0]
    for i in range(n):
        blocks = json.loads(json.dumps(plans[i % 4]))
        for j, b in enumerate(blocks):
            run = Run(b["exercise"], b["stage"], b["seed"] + i)
            b["seed"] += i
            for k in range(EXERCISES[b["exercise"]]["count"]):
                field, mm = kast(run.aim, rng, sigma, bx)
                d = {"id": f"{'m' if manual else ''}{j}-{k}", "field": field, "mm": None if manual else mm, "lean": None}
                b["darts"].append(d)
                run.add(d)
        titles = " ".join(t["title"] for at in range(len(blocks)) for t in coach(blocks, at, i, traning.STANDARD)[0] if t)
        for k, word in enumerate(("åt höger", "åt vänster", "sitter")):
            found[k] += word in titles
    return [f / n for f in found]


def test_draget_hors_men_hittas_inte_pa():
    assert andel_drag(26, 20)[0] >= 0.9
    assert andel_drag(36, 20)[0] >= 0.75
    right, left, height = andel_drag(26, 0)
    assert right + left <= 0.08 and height <= 0.08


def test_inklickade_pilar():
    assert andel_drag(26, 40, 60, manual=True)[0] >= 0.9
    right, left, height = andel_drag(26, 0, 100, manual=True)
    assert right + left <= 0.08 and height <= 0.08


def test_steget_vandrar_inte_ivag():
    store, rng = kalibrerad(26), random.Random(5)
    seen = []
    for n in range(1, 31):
        t = spela(Training.new(store, "a", f"{n:04}", "d"), rng, 26)
        store.save(t.data)
        if n >= 10:
            seen += [k["stage"] for k in skills(store, "a")]
    # Upp efter två klarade i rad och ner efter två missar, så steget stannar runt det sanna (5)
    assert 4 <= sum(seen) / len(seen) <= 6.3 and max(seen) <= 8


def test_tipsen_ar_lugna_och_upprepas_inte():
    store = kalibrerad()
    t = Training.new(store, "a", "0001", "d")
    spela(t, random.Random(4), 26)
    for at in range(4):
        for tip in coach(t.data["blocks"], at, 1, traning.STANDARD)[0]:
            if tip:
                text = tip["title"] + tip["text"]
                assert tip["kind"] in ("bra", "prova", "info") and not set("!–—") & set(text)
    # Samma drag i varje runda: högst var fjärde gång
    blocks = [{"exercise": "linje", "stage": 5, "seed": 0, "darts": [{"id": str(i), "field": "S1", "mm": [30 + i % 3, -103], "lean": None} for i in range(15)]}]
    said = [bool(x and x["title"] == "Du drar åt höger") for x in coach(blocks, 0, 0, traning.STANDARD)[0]]
    assert said == [False, False, False, False, True]
