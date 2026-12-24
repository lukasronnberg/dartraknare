"""Tränar nätet som hittar spetsen längs en pil. Körs av forbattra.py."""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dartraknare import tip_net  # noqa: E402

STEPS, BATCH = 700, 40


NONE = tip_net.WIDTH  # rutan för "ingen spets"


def add_shadow(before, after, u, rng):
    """Ritar en skugga från spetsen (kolumn `u`) ungefär i pilens förlängning, som när pilen lutar mot ljuset."""
    x = u - np.arange(tip_net.WIDTH)[None, :]  # avstånd framför spetsen
    y = np.arange(tip_net.HEIGHT)[:, None] - (tip_net.HEIGHT - 1) / 2
    point, length = rng.uniform(2, 14), rng.uniform(40, 190)
    half = np.where(x < point, 1.3, rng.uniform(4, 6.5))
    edge = rng.uniform(0.8, 1.5) + np.clip(x, 0, None) * rng.uniform(0, 0.02)
    mask = np.clip((half - np.abs(y - np.tan(rng.normal(0, 0.15)) * x)) / edge + 0.5, 0, 1)
    mask = mask * (x > 0) * np.clip((length - x) / 10, 0, 1)
    dark = before * rng.uniform(0.15, 0.6) * rng.uniform(0.9, 1.1, (3, 1, 1))
    return after * (1 - mask) + np.minimum(after, dark) * mask


def augment(s, rng):
    """Slumpad remsa och var spetsen ligger i den. En fjärdedel saknar spets."""
    before, after, tip, y = s["before"], s["after"], s["tip"], None
    scale, turn, side = rng.uniform(0.85, 1.18), rng.normal(0, 0.04), rng.normal(0, 1.5)
    start = rng.uniform(-35, 25) if rng.random() < 0.6 else rng.uniform(-130, 25)
    kind = rng.random()
    if kind < 0.10:  # fel riktning, t.ex. längs skuggan
        turn, y = rng.uniform(0.4, 2 * np.pi - 0.4), NONE
    elif kind < 0.17:  # bredvid pilen
        side, y = rng.choice([-1, 1]) * rng.uniform(9, 40), NONE
    elif kind < 0.25:  # pilen plockas ut
        before, after, y = after, before, NONE
    c, si = np.cos(turn), np.sin(turn)
    d = np.array([[c, -si], [si, c]]) @ s["dir"]
    n = np.array([-d[1], d[0]])
    p = tip_net.patch(before, after, tip + d * start * scale + n * side, d, scale, rng.random() < 0.3)
    b, a = p[:3], p[3:]
    if y is None and rng.random() < 0.35:
        a = add_shadow(b, a, -start - tip_net.U0, rng)
    gain = rng.uniform(0.7, 1.3) * rng.uniform(0.92, 1.08, (3, 1, 1))
    gamma = rng.uniform(0.8, 1.25)
    b, a = (np.clip(np.clip(x * gain, 0, 1) ** gamma, 0, 1) for x in (b, a))
    a = np.clip(a * rng.uniform(0.95, 1.05), 0, 1)
    p = np.clip(np.concatenate([b, a]) + rng.normal(0, rng.uniform(0, 0.03), p.shape), 0, 1)
    return p.astype(np.float32), -start - tip_net.U0 if y is None else y


def train(data, seed=0, steps=STEPS, device="mps", weights=None, wait=lambda: None):
    """`weights` = hur ofta varje kast ska övas på, `wait` anropas mellan stegen så att spelet kan gå före."""
    import torch
    from torch import nn

    torch.manual_seed(seed)
    torch.set_num_threads(2)
    rng = np.random.default_rng(seed)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.c = nn.ModuleList([nn.Conv2d(tip_net.CHANNELS, 16, 3, padding=1), nn.Conv2d(16, 24, 3, padding=1), nn.Conv2d(24, 32, 3, padding=1)])
            self.d = nn.ModuleList([nn.Conv1d(128, 48, 5, padding=2), nn.Conv1d(48, 48, 5, padding=4, dilation=2), nn.Conv1d(48, 48, 5, padding=8, dilation=4), nn.Conv1d(48, 48, 5, padding=16, dilation=8)])
            self.o = nn.Conv1d(48, 1, 1)
            self.drop = nn.Dropout(0.15)

        def forward(self, x):
            for c in self.c:
                x = nn.functional.max_pool2d(torch.relu(c(x)), (2, 1))
            x = self.drop(x.flatten(1, 2))
            for d in self.d:
                x = self.drop(torch.relu(d(x)))
            x = self.o(x)[:, 0]
            return torch.cat([x, torch.zeros_like(x[:, :1])], 1)

    net = Net().to(device)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=0.02)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, steps)
    grid = torch.arange(tip_net.WIDTH).float().to(device)
    share = None if weights is None else np.asarray(weights, float) / np.sum(weights)
    for _ in range(steps):
        wait()
        xs, ys = zip(*(augment(data[i], rng) for i in rng.choice(len(data), BATCH, p=share)))
        x = torch.from_numpy(np.stack([tip_net.features(v) for v in xs])).to(device)
        y = torch.tensor(np.array(ys)).float().to(device)
        target = torch.exp(-((grid[None] - y[:, None]) ** 2) / (2 * 1.5**2))
        none = y == NONE
        target = torch.cat([target * ~none[:, None], none[:, None].float()], 1)
        target = target / target.sum(1, keepdim=True)
        loss = -(target * torch.log_softmax(net(x), 1)).sum(1).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
    w = {}
    for name, layers in (("c", net.c), ("d", net.d)):
        for i, layer in enumerate(layers):
            w |= {f"{name}{i}w": layer.weight, f"{name}{i}b": layer.bias}
    w |= {"ow": net.o.weight, "ob": net.o.bias}
    return {k: v.detach().cpu().numpy().astype(np.float32) for k, v in w.items()}
