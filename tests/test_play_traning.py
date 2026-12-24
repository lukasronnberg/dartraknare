"""Träningen genom hela programmet: kamera, kommandon, sparning och nivå."""
import numpy as np

from dartraknare.play import Game
from dartraknare.throw_test import Log
from real import turn


def make(tmp_path):
    return Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")


def show(g, img, n, rng):
    for _ in range(n):
        g.process(np.clip(img.astype(np.int16) + rng.integers(-2, 3, img.shape), 0, 255).astype(np.uint8))


def test_kameran_kastar_i_traningen(tmp_path):
    g, rng = make(tmp_path), np.random.default_rng(1)
    frames, fields = turn("154516")
    show(g, frames[0], 3, rng)
    assert g.command("/train", {"name": "Eva"}) == {}
    assert g.command("/train-go", {}) == {}
    for f in frames[1:]:
        show(g, f, 12, rng)
    t = g.state()["training"]
    assert [d["field"] for d in t["block"]["turn"]] == fields and t["block"]["n"] == 3 and all(d["mm"] for d in t["block"]["turn"])
    first = t["block"]["turn"][0]["id"]
    assert g.command("/correct", {"id": first, "field": "T20"}) == {}
    assert g.state()["training"]["block"]["turn"][0]["field"] == "T20"
    show(g, frames[0], 12, rng)
    t = g.state()["training"]
    assert t["block"]["closed"] and t["block"]["turn"] == [] and t["block"]["n"] == 3
    assert [e["kind"] for e in g.events].count("train") == 3
    assert make(tmp_path).profiles.trainings_of("Eva")[0]["blocks"][0]["darts"][0]["field"] == "T20"


def test_kommandon_och_profil(tmp_path):
    g = make(tmp_path)
    for body in ({"name": ""}, {"name": "Eva", "focus": "nej"}, {"name": "Eva", "focus": ["x"]}, {}):
        assert g.command("/train", body) is None
    assert g.training_info("Eva")["kind"] == "start" and not g.profiles.trainings_of("Eva")
    g.command("/train", {"name": "Eva"})
    assert g.command("/profile-delete", {"name": "eva"}) is None  # kan inte tas bort mitt i passet
    assert g.command("/dart", {"field": "T20"}) in ({}, None) and g.state()["training"]["block"]["n"] == 0  # inte i introt
    g.command("/train-go", {})
    for _ in range(30):
        assert g.command("/dart", {"field": "S20"}) == {}
    assert g.state()["training"]["phase"] == "resultat"
    assert g.command("/train-go", {}) == {}
    x = g.state()["training"]
    assert x["phase"] == "klart" and x["xp"]["counts"] is False and x["xp"]["total"] == 0 and x["xp"]["why"]  # klickade pilar ger ingen XP
    assert g.command("/train-end", {}) == {} and g.state()["training"] is None
    assert g.training_info("Eva")["kind"] == "pass" and g.profile("Eva")["level"]["level"] == 1
    assert g.command("/profile-delete", {"name": "Eva"}) == {} and not g.profiles.trainings_of("Eva")
