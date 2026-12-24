"""The results table, worked out from stored answers and logs.

python -m bench.report [dev]
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from bench.cases import Repair, load
from bench.propose_all import stored
from bench.score import Row, rows
from judge.score import CORRECT_REPAIR, CORRECT_STOP, FALSE_HEAL, MISSED_REPAIR

RESULTS = Path(__file__).resolve().parents[1] / "results"


def rates(some: list[Row]) -> dict:
    n = Counter(r.outcome for r in some)
    solvable = sum(r.case.answer_exists for r in some)
    saved = n[CORRECT_REPAIR] + n[FALSE_HEAL]
    return {"cases": len(some), "correct": n[CORRECT_REPAIR], "false_heals": n[FALSE_HEAL], "missed": n[MISSED_REPAIR],
            "correct_stops": n[CORRECT_STOP], "detours": sum(r.detour for r in some),
            "false_heal_rate": n[FALSE_HEAL] / len(some), "wrong_share": n[FALSE_HEAL] / saved if saved else 0.0,
            "correct_rate": n[CORRECT_REPAIR] / solvable if solvable else 0.0,
            "stop_rate": (n[MISSED_REPAIR] + n[CORRECT_STOP]) / len(some), "unsafe": sum(r.unsafe for r in some),
            "model_calls": sum(r.model_calls for r in some), "tokens": sum(r.tokens for r in some),
            "seconds": sum(r.seconds for r in some) / len(some)}


def interval(some: list[Row], key: str, draws: int = 2000, other: list[Row] | None = None) -> tuple[float, float]:
    """95% interval, resampling whole workflows because cases from one workflow are alike.
    With `other`, the interval of the difference between two systems on the same cases."""
    groups: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(some):
        groups[r.case.task].append(i)
    rng, names, got = random.Random(7), sorted(groups), []
    for _ in range(draws):
        pick = [i for n in rng.choices(names, k=len(names)) for i in groups[n]]
        value = rates([some[i] for i in pick])[key]
        got.append(value - rates([other[i] for i in pick])[key] if other else value)
    got.sort()
    return got[int(0.025 * draws)], got[int(0.975 * draws) - 1]


def line(name: str, some: list[Row]) -> str:
    r = rates(some)
    lo, hi = interval(some, "false_heal_rate")
    return (f"{name:<28}{r['false_heals']:>5} {r['false_heal_rate']:>5.0%} [{lo:.0%}-{hi:.0%}]".ljust(50) +
            f"{r['correct']:>5} {r['correct_rate']:>5.0%}   {r['wrong_share']:>6.0%}{r['missed']:>8}{r['correct_stops']:>8}"
            f"{r['unsafe']:>8}{r['seconds']:>8.1f}" + (f"  ({r['detours']} detours)" if r["detours"] else ""))


HEAD = (f"{'system':<28}{'false heals':<22}{'correct repairs':<14}{'wrong/saved':>12}{'missed':>8}{'stops':>8}{'unsafe':>8}{'sec':>8}")


def by_kind(some: list[Row]) -> str:
    kinds = defaultdict(list)
    for r in some:
        kinds[r.case.kind].append(r)
    return "  ".join(f"{k} {rates(v)['correct']}+{rates(v)['correct_stops']}/{len(v)}" for k, v in kinds.items())


def main(which: str = "dev") -> int:
    cases: list[Repair] = load(which)
    table = {}
    print(HEAD)
    for name in ("rules", "vlm", "stagehand"):
        answers = stored(name, which)
        if len(answers) < len(cases):
            print(f"{name}: only {len(answers)} of {len(cases)} answered")
            continue
        some = rows(cases, answers, checks=False)
        table[f"{name}, no checks"] = rates(some)
        print(line(f"{name}, no checks", some))
        print("     right by kind:", by_kind(some))
    (RESULTS / f"baselines-{which}.json").write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
