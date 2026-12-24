import random

from dartraknare.ovningar import EXERCISES, GOALS, LIMITS, SIGMA, Run, goal_of, goal_text, play, position, simulate


def darts(*fields, mm=None):
    return [{"id": str(i), "field": f, "mm": mm} for i, f in enumerate(fields)]


def score(exercise, *fields, stage=1, seed=0):
    return play(exercise, stage, seed, darts(*fields))[0].score


def test_poang():
    assert score("linje", "T20", "S20", "D20", "S1") == 3
    assert score("trippel", "T20", "S20", "S5") == 4  # seed 0 börjar på T20
    assert score("bull", "BULL", "25", "S20") == 3
    run, rows = play("dubbel", 1, 0, darts("D20", "S16", "S8", "S16"))
    assert [r["aim"] for r in rows] == ["D20", "D16", "D16", "D16"] and run.aim == "D8"
    assert [r["aim"] for r in play("klockan", 1, 0, darts("MISS", "T1", "S2", "S4"))[1]] == ["S1", "S1", "S2", "S3"]


def test_utgang():
    run = Run("utgang", 1, 3)
    start = run.left
    for d in darts("T20", "T20"):  # bust, och resten av rundan räknas inte
        row = run.add(d)
    assert run.left == start and row["text"] == "Räknas inte"
    run.add(darts("S1")[0])
    assert run.score == 0
    start = run.left
    assert start % 2 == 0 and start <= 40
    row = run.add({"id": "a", "field": f"D{start // 2}"})
    assert row["points"] == 3 and run.left == 0


def test_grupp_kraver_matning():
    near = darts("S20", "S20", "S20", mm=[0, -134])
    assert play("grupp", 5, 0, near)[0].score == 1
    assert play("grupp", 5, 0, [{**d, "id": "m" + d["id"], "mm": None} for d in near])[0].score == 0
    assert position({"id": "1", "field": "S1", "mm": [0, -134]})[0] > 0  # rättad pil: fältets mitt
    assert position({"id": "x1", "field": "MISS", "mm": None}) is None


def test_tabellerna():
    for ex, info in EXERCISES.items():
        assert 2 <= len(info["how"]) <= 3 and info["count"] % 3 == 0
        if ex != "kalibrering":
            assert len(GOALS[ex]) == 10 and list(GOALS[ex]) == sorted(GOALS[ex])
        assert goal_text(ex, 3, goal_of(ex, 3))
    assert list(LIMITS) == sorted(LIMITS, reverse=True)


def test_malen_klaras_lagom_ofta():
    for ex in GOALS:
        for stage in (1, 5, 10):
            rng = random.Random(stage)
            n = 600
            passed = sum(simulate(ex, stage, SIGMA[stage - 1], rng.randrange(100000), rng) >= goal_of(ex, stage) for _ in range(n)) / n
            assert 0.43 <= passed <= 0.75, (ex, stage, passed)
