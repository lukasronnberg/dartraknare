import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from dartraknare import caller
from dartraknare.play import Game
from dartraknare.throw_test import Log
from dartraknare.calibration import calibrate
from real import pasted, turn

RULES = {"start": 501, "legs": 1, "sets": 1, "double_in": False, "double_out": True}


@pytest.fixture
def game(tmp_path):
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    assert g.command("/start", {"names": ["A", "B"], "rules": RULES}) == {}
    return g


def kinds(g):
    return [e["kind"] for e in g.events]


def show(g, img, n, rng):
    for _ in range(n):
        g.process(np.clip(img.astype(np.int16) + rng.integers(-2, 3, img.shape), 0, 255).astype(np.uint8))


def test_camera_plays_a_whole_turn(game):
    rng = np.random.default_rng(1)
    frames, fields = turn("154516")
    show(game, frames[0], 3, rng)
    for f in frames[1:]:
        show(game, f, 12, rng)
    m = game.state()["match"]
    assert [d["field"] for d in m["turn"]] == fields and m["full"] and m["current"] == 0
    assert kinds(game).count("total") == 1
    show(game, frames[0], 12, rng)
    m = game.state()["match"]
    assert m["current"] == 1 and m["turn"] == [] and m["players"][0]["left"] == 501 - m["players"][0]["last"]
    assert len(game.log.throws) == 3 and all(t["source"] == "spel" for t in game.log.throws)
    # Tom tavla flyttar inte turen en gång till
    show(game, frames[0], 30, rng)
    assert game.state()["match"]["current"] == 1


def test_correction_is_called_again(game):
    for f in ("S20", "S20", "S20"):
        game.command("/dart", {"field": f})
    dart = game.state()["match"]["turn"][2]["id"]
    assert game.command("/correct", {"id": dart, "field": "T20"}) == {}
    totals = [e for e in game.events if e["kind"] == "total"]
    assert [t["score"] for t in totals] == [60, 100] and totals[1]["corrected"]


def test_undo_reopens_previous_turn(game):
    game.command("/dart", {"field": "T20"})
    game.command("/next", {})
    assert game.state()["match"]["current"] == 1
    assert game.command("/undo", {}) == {}
    m = game.state()["match"]
    assert m["current"] == 0 and len(m["turn"]) == 1


def test_match_survives_restart(game, tmp_path):
    game.command("/dart", {"field": "T20"})
    again = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    assert again.state()["match"]["players"] == game.state()["match"]["players"]


def test_bad_input_is_refused(game):
    assert game.command("/dart", {"field": "T21"}) is None
    assert game.command("/start", {"names": [], "rules": RULES}) is None
    assert game.command("/start", {"names": ["A"], "rules": {**RULES, "legs": "x"}}) is None
    assert game.command("/correct", {"id": "nope", "field": "S1"}) is None


def test_every_possible_total_and_finish_has_a_call():
    assert {"score_0", "score_26", "score_180", "require_170", "require_2"} <= set(caller.CALLS)
    assert "score_179" not in caller.CALLS and "require_169" not in caller.CALLS
    assert caller.words(180) == "one hundred and eighty" and caller.words(100) == "one hundred"


def test_own_recording_wins_and_can_be_removed(tmp_path):
    for source in ("mac", "gemini"):
        (tmp_path / source).mkdir()
        (tmp_path / source / "score_60.wav").write_bytes(b"x")
    assert caller.find("score_60", tmp_path)[1] == "gemini"
    assert caller.record("score_60", b"mitt", "audio/webm", tmp_path)
    assert caller.find("score_60", tmp_path)[1] == "egna"
    assert not caller.record("../../x", b"x", "audio/webm", tmp_path)
    assert caller.forget("score_60", tmp_path) and caller.find("score_60", tmp_path)[1] == "gemini"


def test_gemini_request_and_answer(monkeypatch):
    import base64
    import io

    t = np.arange(24000) / 24000
    wav = caller.to_wav(np.concatenate([np.zeros(12000), 0.3 * np.sin(2000 * t), np.zeros(12000)]), 24000)
    sent = {}

    def fake(request, timeout):
        sent.update(json.loads(request.data), headers=dict(request.header_items()))
        audio = {"type": "audio", "data": base64.b64encode(wav).decode()}
        return io.BytesIO(json.dumps({"steps": [{"type": "model_output", "content": [audio]}]}).encode())

    monkeypatch.setattr(caller.urllib.request, "urlopen", fake)
    out = caller.synthesize("One hundred and eighty!", "loud", "Algenib", "hemlig")
    assert out == wav
    assert sent["generation_config"]["speech_config"] == [{"voice": "Algenib"}] and "hemlig" not in json.dumps(sent["input"])


def plain_of(text):
    """Texterna i ett anrop, utan utdragna vokaler."""
    by_script = {caller.script(k, 3)[0]: caller.CALLS[k] for k in caller.CALLS}
    return [by_script[t] for t in text.split(" <long pause> ")]


def test_choosing_a_take_and_creating_calls(tmp_path, monkeypatch):
    t = np.arange(24000) / 24000
    made = []

    def fake(text, style, voice, key):
        made.append(text)
        one = np.concatenate([np.zeros(24000), 0.2 * np.sin(2 * np.pi * 200 * t), np.zeros(24000)])
        return caller.to_wav(np.tile(one, text.count("<long pause>") + 1), 24000)

    # Första gången hör kontrollen fel på ett utrop, så det görs om
    wrong = iter([True])
    monkeypatch.setattr(caller, "heard", lambda data, n, key: [
        "fel" if t == "twenty six" and next(wrong, False) else t for t in map(caller._plain, plain_of(made[-1]))])
    monkeypatch.setattr(caller, "ThreadPoolExecutor", lambda n: ThreadPoolExecutor(1))

    answers = iter(["h2", "x", "3"])
    monkeypatch.setattr(caller, "FOLDER", tmp_path)
    monkeypatch.setattr(caller, "synthesize", fake)
    monkeypatch.setattr(caller.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr("sys.argv", ["caller"])
    monkeypatch.setenv("GEMINI_API_KEY", "hemlig")
    keep = ("score_140", "score_180", "score_100", "score_57", "leg", "score_26", "require_40")
    monkeypatch.setattr(caller, "CALLS", {k: caller.CALLS[k] for k in keep})
    caller.main()
    assert all((tmp_path / "gemini" / f"{k}.wav").exists() for k in keep)
    count = len(made)
    assert any(m.startswith("One huuuuuuundred!") for m in made)
    caller.main()  # inget skapas om
    assert len(made) == count


def test_scripts_stay_readable():
    for key in caller.CALLS:
        for take in caller.TAKES:
            text, style = caller.script(key, take)
            assert text and len(style) < 260
    assert caller.script("score_57", 1)[0] == "Fifty-seven!"
    assert caller.script("score_57", 2)[0] == "Fifty-seeven!"
    assert caller.script("require_57", 3)[0] == "You require fifty-seven."


def test_big_scores_are_louder():
    def rms(key):
        x = 0.2 * np.sin(2 * np.pi * 220 * np.arange(24000) / 24000)
        y = np.frombuffer(caller.punch(caller.to_wav(x, 24000), key)[44:], np.int16)[:24000] / 32768
        assert np.abs(y).max() < 1
        return np.sqrt((y**2).mean())
    assert rms("score_180") > rms("score_100") > rms("score_57") > rms("require_57")


def test_key_is_saved_privately(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("ANNAT=1\nGEMINI_API_KEY=gammal\n")
    monkeypatch.setattr(caller, "KEY_FILE", f)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(caller.getpass, "getpass", lambda _: " abcdefghij0123456789_-X ")
    caller.save_key()
    assert caller.load_key() == "abcdefghij0123456789_-X"
    assert f.read_text().startswith("ANNAT=1") and f.stat().st_mode & 0o077 == 0
    monkeypatch.setattr(caller.getpass, "getpass", lambda _: "kort")
    with pytest.raises(SystemExit):
        caller.save_key()
    assert caller.load_key() == "abcdefghij0123456789_-X"


def test_gaps_between_words_are_closed():
    tone = 0.5 * np.sin(2 * np.pi * 200 * np.arange(12000) / 24000)
    x = np.concatenate([tone, np.zeros(4800), tone, np.zeros(4800), tone])
    y = caller.glide(x, 24000)
    assert 36000 <= len(y) < 38500
    assert abs(len(caller.glide(tone, 24000)) - 12000) < 300


@pytest.mark.parametrize("how", ["match", "mode", "drill", "training"])
def test_turn_with_only_wall_darts_moves_on(tmp_path, how):
    g = Game(log=Log(tmp_path / "throws", "spel"), saved=tmp_path / "match.json")
    rng = np.random.default_rng(6)
    frames, _ = turn("154516")
    cal = calibrate(frames[0])
    wall = pasted(frames[0], frames[0], frames[1], cal.image_points([[-260, 0]])[0] - cal.image_points([[-89.3, -62.6]])[0])
    show(g, frames[0], 15, rng)
    if how == "match":
        assert g.command("/start", {"names": ["A", "B"], "rules": RULES}) == {}
    elif how == "mode":
        assert g.command("/start", {"names": ["A", "B"], "rules": {}, "mode": "cricket"}) == {}
    elif how == "drill":
        assert g.command("/drill", {"name": "Eva", "target": "T20", "count": 30}) == {}
    else:
        assert g.command("/train", {"name": "Eva"}) == {} and g.command("/train-go", {}) == {}
    show(g, wall, 90, rng)
    assert [t["guess"] for t in g.current] == ["MISS"]
    show(g, frames[0], 90, rng)
    if how in ("match", "mode"):
        assert g.match.state().current == 1
    elif how == "drill":
        assert g.drill["closed"] and len(g.drill["darts"]) == 3
    else:
        assert g.training.block["closed"] and len(g.training.block["darts"]) == 3
