"""Proposers pick one candidate, or none. They cannot choose an action, a value or an address."""
from __future__ import annotations

import math
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable, Protocol

from .dom import url_shape


@dataclass(frozen=True)
class Proposal:
    index: int | None  # position in the candidate list, or None for "it is not here"
    confidence: float  # 0 to 1
    proposer: str


class Proposer(Protocol):
    name: str

    def propose(self, step, candidates: list[dict], picture: Callable[[], bytes] | None = None) -> Proposal:
        """`picture` takes a screenshot of the page, for proposers that look at it."""


def _exact(a: str, b: str) -> float:
    return float(a.lower() == b.lower())


def _close(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower(), autojunk=False).ratio()


def _words(a: str, b: str) -> float:
    x, y = set(a.lower().split()), set(b.lower().split())
    return len(x & y) / max(len(x), len(y)) if x and y else 0.0


def _shape(a: str, b: str) -> float:
    return _close(url_shape(a), url_shape(b))


# In the style of Similo: many weak signals, with the more stable ones weighted higher.
WEIGHTS = {
    "tag": (1.5, _exact), "id": (1.5, _exact), "name_attr": (1.5, _exact), "test_id": (1.5, _exact),
    "name": (1.5, _close), "neighbours": (1.5, _words),
    "role": (0.5, _exact), "type": (0.5, _exact), "cls": (0.5, _close), "href": (0.5, _shape),
    "title": (0.5, _close), "placeholder": (0.5, _close), "heading": (0.5, _close), "css": (0.5, _close),
}
BOX_WEIGHT = 0.5


def similarity(recorded: dict, candidate: dict) -> float:
    """0 to 1. Only signals the recorded element had are counted."""
    got = total = 0.0
    for key, (weight, compare) in WEIGHTS.items():
        old = recorded.get(key, "")
        if old:
            total += weight
            got += weight * compare(old, candidate.get(key, ""))
    if "box" in recorded:
        dx, dy = (recorded["box"][i] - candidate["box"][i] for i in (0, 1))
        total += BOX_WEIGHT
        got += BOX_WEIGHT * max(0.0, 1 - math.hypot(dx, dy) / 500)
    return got / total if total else 0.0


class Rules:
    """Weighted similarity. `cutoff` is a placeholder until M3 tunes it on development apps."""

    name = "rules"

    def __init__(self, cutoff: float = 0.5):
        self.cutoff = cutoff

    def propose(self, step, candidates: list[dict], picture=None) -> Proposal:
        scores = [similarity(step.target["fingerprint"], c) for c in candidates]
        if not scores:
            return Proposal(None, 1.0, self.name)
        best = max(range(len(scores)), key=scores.__getitem__)
        if scores[best] < self.cutoff:
            return Proposal(None, 1 - scores[best], self.name)
        return Proposal(best, scores[best], self.name)
