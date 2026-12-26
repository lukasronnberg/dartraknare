# Darträknaren

**A steel-tip dart scorer that watches a real board through an iPhone, and turns the living room into a TV darts arena.**

![A 301 match on the scoreboard](docs/bilder/match.jpg)

Throw a dart and it is scored, called and cheered. Pull the darts out and it is the next player's turn. Nobody touches the computer. Everything runs locally on a Mac: one phone on a tripod, classic computer vision, a small neural network and a scoreboard in the browser. The interface is in Swedish; the caller, of course, is British.

## How a dart becomes a score

![Calibration lines and detected dart tips on a real photo](docs/bilder/igenkanning.jpg)

1. **Calibration.** The board is found by its colours, then fitted to its wires. That gives a homography from pixels to millimetres, with an error of about half a millimetre. Ring widths are measured rather than assumed, since they vary between boards.
2. **Tracking.** A state machine compares each still frame with the empty board and with the previous dart. It tells a new dart from a hand, a shadow, a removed dart or a number ring that got knocked out of place.
3. **The tip.** Shadows start exactly where the tip ends, so simple differencing overshoots. An ensemble of three small CNNs, trained on hand-marked throws, points out the tip. Inference is plain NumPy; PyTorch is only needed for training.
4. **Learning.** Every 300 throws the network retrains in the background on what it has seen, with the player's corrections weighing the most. The new network replaces the old one only if it is better on unseen throws at the 95 % level (exact one-sided McNemar test).

**Accuracy.** On 2,499 throws that the network had not been trained on, 2,418 got the right field (97 %). Throws that nobody corrected count as right, so the true figure may be slightly lower. With a single camera, most remaining errors are darts within a millimetre of a wire or hidden behind another dart. So far, all six retraining runs have kept the original network: none of the challengers was significantly better.

## What it does

- **Games:** 301/501/701 with legs and sets, Cricket, Around the Clock and Killer.
- **Party modes:** seven games drawn on the board itself, such as Erövra, where you conquer and defend fields, and Zombienatten, where everyone defends the pub from zombies together. Its endless night gets harder every round, and between rounds you throw at the board to upgrade your darts.
- **Computer opponents** at five levels, throwing 3D darts with a realistic scatter.
- **An adaptive crowd.** It holds its breath before a match dart, groans when you miss it, and knows the rules of every mode.
- **A caller** for every score from 0 to 180, with checkouts.
- **Replays** in 3D after big scores and wins.
- **Profiles and coaching:** scatter, bias, dart angle, the best target for your own scatter, and training that adapts to you.

| Erövra, a party mode | 180 |
|---|---|
| ![Three players own fields on the board](docs/bilder/erovra.jpg) | ![Full-screen 180](docs/bilder/180.jpg) |

## Try it

You need a Mac. An iPhone XR or newer on a tripod does the scoring, but you can also click the darts in on the board.

```bash
git clone https://github.com/lukasronnberg/dartraknare.git
cd dartraknare
./installera.command
```

The installer asks before it fetches [uv](https://docs.astral.sh/uv), sets up Python and puts an app in `~/Applications`. To run it directly:

```bash
uv run python -m dartraknare.play               # with the iPhone
uv run python -m dartraknare.play --no-camera   # click the darts in
uv run pytest                                   # the tests
```

`exempel/kast` holds eight real rounds with before and after photos. Copy them to `throws/` and run `uv run python -m dartraknare.replay` to score them again.

## Where things are

| Path | What |
|---|---|
| `dartraknare/calibration.py`, `board.py` | Board to millimetres |
| `dartraknare/tracker.py`, `darts.py`, `tip_net.py` | From frames to darts |
| `dartraknare/larande.py`, `training/` | Retraining and the test a new network must pass |
| `dartraknare/game.py`, `lagen.py`, `play.py` | Rules, modes and the local server |
| `dartraknare/atmosphere.py`, `ljud.js` | What the crowd feels, and the sound engine |
| `dartraknare/kast3d.js`, `repris.js` | 3D darts and replays |

No web framework and no build step: a Python standard library server and plain JavaScript.

## Sound

The caller and the crowd are AI-generated voices, made with Gemini and mixed by the code here. Board hits and effects come from CC0 recordings, and some of the zombies from the openly licensed Zombies Sound Pack by artisticdude, all listed in [KALLOR.md](dartraknare/scenljud/KALLOR.md). No music is included: put your own files in `musik/` and the game plays them at the right moments.

## How it was made

Designed, play-tested and directed by Lukas Rönnberg; the code was written with Claude Code.

## License

The code is under the [MIT license](LICENSE). Winmau is a trademark of its owner, and the project has no connection to them.
