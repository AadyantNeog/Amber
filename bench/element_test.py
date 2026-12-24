"""Set C: real changes to single controls. Proposers and pre-checks only, as no workflow is run.

python -m bench.element_test [dev|test] [ask]     dev is the 26 hand-matched Gitea breaks; ask asks the proposers first
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from types import SimpleNamespace

from amber.check import pre_check
from amber.match import CUTOFF
from bench import element_dev
from bench.build_a import SETS
from bench.build_c import WORK, shot_name
from bench.propose_all import store, stored, unload
from bench.report import RESULTS, matcher_then_vlm

NAMES = (("rules", "rules"), ("matcher", "matcher"), ("vlm", "VLM"), ("both", "matcher>VLM"))


def cases(which: str) -> list[dict]:
    if which == "dev":
        return [{**c, "unlisted": False} for c in element_dev.cases()]
    data = json.loads((SETS / "c.json").read_text(encoding="utf-8"))
    return [{**c, "found": data["controls"][f"{c['app']}/{c['version']}{c['page']}"], "right": c["answers"]} for c in data["cases"]]


def step_of(c: dict) -> SimpleNamespace:
    e = c["element"]
    typed = e["editable"] and e["role"] in ("textbox", "searchbox", "spinbutton")
    return SimpleNamespace(action="fill" if typed else "click", target={"fingerprint": {k: v for k, v in e.items() if v}})


def in_picture(c: dict) -> list[dict]:
    """The candidates with their places in the picture, which was taken in a taller window."""
    places = WORK / "shots" / f"{shot_name(c['app'], c['version'], c['page'])}.json"
    if not places.exists():
        return c["found"]
    from bench.sheet import placed
    name = shot_name(c["app"], c["version"], c["page"])
    return [{**k, "box": placed(name, k, i) or k["box"]} for i, k in enumerate(c["found"])]


def ask(name: str, which: str) -> None:
    from amber.match import Matcher
    from amber.propose import Rules
    from amber.vlm import OllamaVlm
    proposer = {"rules": lambda: Rules(0.0), "matcher": Matcher, "vlm": OllamaVlm}[name]()
    answers = stored(name, f"{which}-c")
    for n, c in enumerate(cases(which)):
        if c["id"] in answers:
            continue
        shot = WORK / "shots" / f"{shot_name(c['app'], c['version'], c['page'])}.jpg"
        found = in_picture(c) if name == "vlm" else c["found"]
        p = proposer.propose(step_of(c), found, shot.read_bytes)
        answers[c["id"]] = {"index": p.index, "confidence": round(p.confidence, 4), "model_calls": int(name == "vlm"),
                            "picked": c["found"][p.index]["name"][:80] if p.index is not None else None}
        if name == "vlm" and n % 50 == 49:
            unload()
    store(name, f"{which}-c", answers, "set C, elements only")


def outcome(c: dict, answer: dict, checks: bool) -> str:
    exists = bool(c["right"]) or c["unlisted"]
    i = answer["index"]
    if i is not None and checks and pre_check(step_of(c), c["found"][i], 1):
        i = None
    if i is None:
        return "missed" if exists else "correct stop"
    return "correct" if i in c["right"] else "wrong"


def interval(some: list[tuple[dict, str]], value, draws: int = 1000) -> tuple[float, float]:
    groups = defaultdict(list)
    for c, o in some:
        groups[(c["app"], c["page"])].append((c, o))
    rng, names = random.Random(3), sorted(groups)
    got = sorted(value([x for n in rng.choices(names, k=len(names)) for x in groups[n]]) for _ in range(draws))
    return got[int(0.025 * draws)], got[int(0.975 * draws) - 1]


def wrong(some) -> float:
    return sum(o == "wrong" for _, o in some) / len(some)


def correct(some) -> float:
    return sum(o == "correct" for _, o in some) / max(sum(bool(c["right"]) or c["unlisted"] for c, _ in some), 1)


def main(which: str = "dev") -> int:
    every = cases(which)
    table = {"cases": len(every), "solvable": sum(bool(c["right"]) or c["unlisted"] for c in every), "systems": {}}
    print(f"== C {which}: {table['cases']} controls, {table['solvable']} solvable")
    for name, label in NAMES:
        answers = matcher_then_vlm(stored("matcher", f"{which}-c"), stored("vlm", f"{which}-c"), CUTOFF) if name == "both" else stored(name, f"{which}-c")
        for checks in (False, True):
            some = [(c, outcome(c, answers[c["id"]], checks)) for c in every]
            n = Counter(o for _, o in some)
            row = {"correct": n["correct"], "wrong": n["wrong"], "missed": n["missed"], "correct_stops": n["correct stop"],
                   "correct_rate": correct(some), "wrong_rate": wrong(some), "correct_95": interval(some, correct),
                   "wrong_95": interval(some, wrong), "vlm_calls": sum(answers[c["id"]].get("model_calls", 0) for c in every),
                   "by_app": {a: dict(Counter(o for c, o in some if c["app"] == a)) for a in sorted({c["app"] for c in every})}}
            table["systems"][f"{label}{' + pre-check' if checks else ''}"] = row
            print(f"{label + (' + pre-check' if checks else ''):<26} correct {row['correct']:>3} ({row['correct_rate']:.0%} "
                  f"[{row['correct_95'][0]:.0%}-{row['correct_95'][1]:.0%}])  wrong {row['wrong']:>3} ({row['wrong_rate']:.0%})  "
                  f"missed {row['missed']:>2}  stops {row['correct_stops']:>2}  VLM calls {row['vlm_calls']}")
    sure = [(c, stored("matcher", f"{which}-c")[c["id"]]) for c in every]
    kept = [(c, a) for c, a in sure if a["confidence"] >= CUTOFF]
    table["matcher_when_sure"] = {"cases": len(kept), "right": sum(a["index"] in c["right"] for c, a in kept)}
    print(f"matcher sure on {len(kept)} of {len(every)}: {table['matcher_when_sure']['right']} right")
    (RESULTS / f"elements-{which}.json").write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    which = (sys.argv[1:] or ["dev"])[0]
    if "ask" in sys.argv:
        for n in ("rules", "matcher", "vlm"):
            ask(n, which)
    sys.exit(main(which))
