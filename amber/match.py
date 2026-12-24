"""The small trained matcher: which candidate is the recorded element, and how sure are we?

Two stages. A gradient-boosted model scores every candidate on simple comparisons. A second small
model looks at how clearly the best one wins and turns that into the chance that it is right, which
is what decides between trusting it and asking a vision model.
"""
from __future__ import annotations

import math
import pickle
import re
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .dom import url_shape
from .propose import Proposal

MODEL = Path(__file__).with_name("match.pkl")
CUTOFF = 0.9  # below this confidence the VLM is asked; chosen on development apps
TEXTS = ("name", "text", "heading", "neighbours", "title", "placeholder")
SAME = ("tag", "role", "type", "id", "name_attr", "test_id")
RELATIVE = ("name_close", "name_words", "neighbours_words", "href_close", "cls_words", "near", "css_close")


def _close(a: str, b: str) -> float:
    return SequenceMatcher(None, a[:80].lower(), b[:80].lower(), autojunk=False).ratio()


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", s).lower()))


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _prepare(e: dict) -> dict:
    href = url_shape(e.get("href", ""))
    return {**{k: e.get(k, "") or "" for k in (*TEXTS, *SAME, "css")}, "href": href, "raw": e.get("href", ""),
            "tokens": {k: _tokens(e.get(k, "") or "") for k in (*TEXTS, "cls")}, "href_tokens": _tokens(href),
            "box": e.get("box") or [0, 0, 0, 0]}


def compare(was: dict, now: dict) -> dict[str, float]:
    """Simple comparisons of two prepared elements. -1 stands for "the recorded one had nothing here"."""
    f: dict[str, float] = {}
    for k in ("name", "neighbours", "heading"):
        f[f"{k}_close"] = _close(was[k], now[k]) if was[k] else -1.0
    for k in TEXTS:
        f[f"{k}_words"] = _overlap(was["tokens"][k], now["tokens"][k]) if was["tokens"][k] else -1.0
    a, b = was["tokens"]["name"], now["tokens"]["name"]
    f["name_kept"] = len(a & b) / len(a) if a else -1.0
    f["name_inside"] = float(bool(was["name"]) and was["name"].lower() in now["name"].lower())
    f["now_unnamed"] = float(not now["name"])
    f["was_unnamed"] = float(not was["name"])
    for k in SAME:
        f[f"{k}_same"] = float(was[k] == now[k]) if was[k] else -1.0
    f["cls_words"] = _overlap(was["tokens"]["cls"], now["tokens"]["cls"]) if was["tokens"]["cls"] else -1.0
    f["css_close"] = _close(was["css"][-80:], now["css"][-80:])
    f["href_same"] = float(was["raw"] == now["raw"]) if was["raw"] else -1.0
    f["href_shape_same"] = float(was["href"] == now["href"]) if was["href"] else -1.0
    f["href_close"] = _close(was["href"], now["href"]) if was["href"] else -1.0
    f["href_end_same"] = float(was["href"].rstrip("/").rsplit("/", 1)[-1] == now["href"].rstrip("/").rsplit("/", 1)[-1]) if was["href"] else -1.0
    f["href_gained"] = float(not was["href"] and bool(now["href"]))
    (x, y, w, h), (X, Y, W, H) = was["box"], now["box"]
    f["near"] = math.exp(-math.hypot(x - X, y - Y) / 300)
    f["dx"], f["dy"] = min(abs(x - X), 1500) / 1500, min(abs(y - Y), 1500) / 1500
    f["size"] = min(w, W) * min(h, H) / max(max(w, W) * max(h, H), 1)
    return f


def table(was: dict, candidates: list[dict]) -> np.ndarray:
    """One row of features per candidate, including how each compares with the best of the others."""
    old = _prepare(was)
    plain = [compare(old, _prepare(c)) for c in candidates]
    names = list(plain[0])
    rows = np.array([[p[n] for n in names] for p in plain], dtype=np.float32)
    extra = []
    for n in RELATIVE:
        col = rows[:, names.index(n)]
        top = np.sort(col)[::-1]
        best_other = np.where(col == top[0], top[1] if len(top) > 1 else -1.0, top[0])
        extra.append(col - best_other)
    return np.column_stack([rows, *extra, np.full(len(rows), len(rows), dtype=np.float32)])


def clarity(scores: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """What the second model sees: how good the best candidate is, and how far ahead."""
    order = np.argsort(-scores)
    top = scores[order]
    second = top[1] if len(top) > 1 else 0.0
    return np.concatenate([[top[0], second, top[0] - second, top.sum(), len(top)], rows[order[0]]])


class Matcher:
    """Proposes the best candidate with a calibrated confidence. Says none when none is likelier."""

    name = "matcher"

    def __init__(self, model: dict | None = None):
        self.model = model or pickle.loads(MODEL.read_bytes())

    def scores(self, was: dict, candidates: list[dict]) -> tuple[np.ndarray, np.ndarray]:
        rows = table(was, candidates)
        if reader := self.model.get("reader"):
            rows = np.column_stack([rows, reader(was, candidates)])
        return self.model["rank"].predict_proba(rows)[:, 1], rows

    def propose(self, step, candidates: list[dict], picture=None) -> Proposal:
        if not candidates:
            return Proposal(None, 1.0, self.name)
        scores, rows = self.scores(step.target["fingerprint"], candidates)
        sure = float(self.model["sure"].predict_proba(clarity(scores, rows)[None])[0, 1])
        return Proposal(int(scores.argmax()), sure, self.name)


class MatcherThenVlm:
    """Trust the matcher when it is sure, and ask the vision model when it is not."""

    def __init__(self, matcher: Matcher, vlm, cutoff: float):
        self.matcher, self.vlm, self.cutoff = matcher, vlm, cutoff
        self.name = f"{matcher.name}>{vlm.name}"

    def propose(self, step, candidates: list[dict], picture=None) -> Proposal:
        first = self.matcher.propose(step, candidates)
        return first if first.index is not None and first.confidence >= self.cutoff else self.vlm.propose(step, candidates, picture)
