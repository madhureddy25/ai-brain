"""The AI that drives the rover: a small neural network. It sees distances all around it and the direction to its goal, and says
how much it wants to push and to turn. It learned that by itself (bench/train_driver.py), and only for speed."""
from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path

import numpy as np

SECTORS, FAR = 24, 4.0          # directions in which it sees, and how far, in m
INPUTS = SECTORS + 6
SHAPE = (INPUTS, 32, 32, 2)
PUSH, BRAKE, TURN = 0.30, 0.60, 1.5
WEIGHTS = Path(__file__).with_name("driver.npz")


def look(dist: np.ndarray, goal: np.ndarray, speed: np.ndarray, turn: np.ndarray, last: np.ndarray) -> np.ndarray:
    """What the network gets. dist: (n, SECTORS) nearest thing in each direction, measured from the side of the rover, starting
    straight ahead and going left; goal: (n, 2) metres ahead and to the left; last: (n, 2) what it said last."""
    d = np.hypot(goal[:, 0], goal[:, 1])[:, None]
    near = 1.0 / (0.3 + np.clip(dist, 0, FAR)) / (1 / 0.3)
    return np.concatenate([near, goal / np.maximum(d, 0.1), np.clip(d, 0, FAR) / FAR, speed[:, None] * 2, turn[:, None] / TURN, last[:, :1]], axis=1)


def sizes() -> int:
    return sum(a * b + b for a, b in pairwise(SHAPE))


def think(weights: np.ndarray, x: np.ndarray) -> np.ndarray:
    """weights: (n, sizes()) or (sizes(),); x: (n, INPUTS). Two numbers between -1 and 1 for each."""
    own, i = weights.ndim == 2, 0
    for a, b in pairwise(SHAPE):
        w, c = weights[..., i:i + a * b], weights[..., i + a * b:i + a * b + b]
        i += a * b + b
        x = np.einsum("ni,nij->nj", x, w.reshape(-1, a, b)) + c if own else x @ w.reshape(a, b) + c
        x = np.tanh(x)
    return x


def wish(out: np.ndarray, speed: float) -> tuple[float, float, float]:
    """In the words of the brain: push in m/s2, bend in 1/m, and how it would turn on the spot, in rad/s, if it cannot go on."""
    push, turn = float(out[0]) * (PUSH if out[0] > 0 else BRAKE), float(out[1]) * TURN
    then = speed + push * 0.1
    return (push, max(-6.0, min(6.0, turn / max(then, 0.1))), turn) if then >= 0.01 else (-BRAKE, 0.0, turn)


class Driver:
    def __init__(self, weights: np.ndarray | None = None) -> None:
        self.w = np.load(WEIGHTS)["w"].astype(float) if weights is None else weights
        self.last = np.zeros((1, 2))

    def __call__(self, dist: np.ndarray, goal: tuple[float, float], speed: float, turn: float) -> tuple[float, float, float]:
        self.last = think(self.w, look(dist[None], np.array([goal]), np.array([speed]), np.array([turn]), self.last))
        return wish(self.last[0], speed)


def sectors(angles: np.ndarray, dist: np.ndarray, own: float = 0.2) -> np.ndarray:
    """From the rays of a laser scanner (angle to the left, distance from the middle) to the nearest thing in each direction."""
    k = np.floor((angles % (2 * math.pi)) / (2 * math.pi) * SECTORS + 0.5).astype(int) % SECTORS
    out = np.full(SECTORS, FAR)
    np.minimum.at(out, k, np.maximum(0.0, dist - own))
    return out
