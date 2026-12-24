"""The results table, worked out from stored answers and logs.

python -m bench.report [dev]
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from amber.match import CUTOFF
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
            "stop_rate": (n[MISSED_REPAIR] + n[CORRECT_STOP]) / len(some), "unsafe": sum(r.unsafe for r in some), "approvals": sum(r.asked for r in some),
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


def cutoff_curve(trusted: list[Row]) -> list[tuple[float, float, float]]:
    """(cut-off, correct repair rate, false-heal rate) for every cut-off on the proposer's confidence,
    from its results without checks."""
    solvable = max(sum(r.case.answer_exists for r in trusted), 1)
    out, right, wrong = [(1.01, 0.0, 0.0)], 0, 0
    ordered = sorted(trusted, key=lambda r: -r.confidence)
    for i, r in enumerate(ordered):
        right += r.outcome == CORRECT_REPAIR
        wrong += r.outcome == FALSE_HEAL
        if i + 1 == len(ordered) or ordered[i + 1].confidence != r.confidence:
            out.append((r.confidence, right / solvable, wrong / len(trusted)))
    return out


def rate_at(curve: list[tuple[float, float, float]], correct: float) -> float:
    """The lowest false-heal rate a cut-off can reach while keeping at least this correct repair rate."""
    return min((f for _, c, f in curve if c >= correct - 1e-9), default=float("nan"))


def hypothesis_1(cases: list[Repair], answers: dict, draws: int = 1000) -> dict:
    """At the same correct repair rate, do checks give fewer false heals than being more cautious?"""
    checked, trusted = rows(cases, answers, checks=True), rows(cases, answers, checks=False)

    def gap(with_checks: list[Row], without: list[Row]) -> tuple[float, float]:
        r = rates(with_checks)
        return r["false_heal_rate"], rate_at(cutoff_curve(without), r["correct_rate"])

    mine, cautious = gap(checked, trusted)
    groups = defaultdict(list)
    for i, c in enumerate(cases):
        groups[c.task].append(i)
    rng, got = random.Random(3), []
    for _ in range(draws):
        pick = [i for n in rng.choices(sorted(groups), k=len(groups)) for i in groups[n]]
        a, b = gap([checked[i] for i in pick], [trusted[i] for i in pick])
        got.append(a - b)
    got.sort()
    return {"with_checks": mine, "cutoff_at_same_correct_rate": cautious,
            "difference_95": [got[int(0.025 * draws)], got[int(0.975 * draws) - 1]], "supported": got[int(0.975 * draws) - 1] < 0}


def hypothesis_2(cases: list[Repair], answers: dict) -> dict:
    """Do checks at least halve false heals and lose at most 10 points of correct repairs?"""
    off, on = rows(cases, answers, checks=False), rows(cases, answers, checks=True)
    a, b = rates(off), rates(on)
    lost = a["correct_rate"] - b["correct_rate"]
    return {"false_heals": [a["false_heal_rate"], b["false_heal_rate"]], "correct": [a["correct_rate"], b["correct_rate"]],
            "false_heal_change_95": interval(on, "false_heal_rate", other=off), "correct_change_95": interval(on, "correct_rate", other=off),
            "supported": b["false_heal_rate"] <= a["false_heal_rate"] / 2 and lost <= 0.10}


def matcher_then_vlm(matcher: dict, vlm: dict, cutoff: float) -> dict:
    """The matcher's answer where it is sure enough, and the VLM's where it is not."""
    out = {}
    for case, m in matcher.items():
        sure = m["index"] is not None and m["confidence"] >= cutoff
        out[case] = {**m, "model_calls": 0, "tokens": 0} if sure else vlm[case]
    return out


def hypothesis_3(cases: list[Repair], matcher: dict, vlm: dict, cutoff: float) -> dict:
    """At least half the VLM calls saved, for at most two more points of false heals?"""
    both, alone = (rates(rows(cases, a, checks=True)) for a in (matcher_then_vlm(matcher, vlm, cutoff), vlm))
    saved_calls = 1 - both["model_calls"] / alone["model_calls"]
    more = both["false_heal_rate"] - alone["false_heal_rate"]
    return {"cutoff": cutoff, "vlm_calls": [alone["model_calls"], both["model_calls"]], "calls_saved": saved_calls,
            "false_heals": [alone["false_heal_rate"], both["false_heal_rate"]], "correct": [alone["correct_rate"], both["correct_rate"]],
            "supported": saved_calls >= 0.5 and more <= 0.02}


SYSTEMS = (("rules", "rules"), ("matcher", "matcher"), ("vlm", "VLM"), ("both", "matcher>VLM"), ("stagehand", "Stagehand"))


def answers_of(name: str, which: str) -> dict:
    if name != "both":
        return stored(name, which)
    m, v = stored("matcher", which), stored("vlm", which)
    return matcher_then_vlm(m, v, CUTOFF) if m and v else {}


def main(which: str = "dev") -> int:
    cases: list[Repair] = load(which)
    table: dict = {"cases": len(cases), "systems": {}}
    print(HEAD)
    for name, label in SYSTEMS:
        answers = answers_of(name, which)
        if len(answers) < len(cases):
            print(f"{name}: only {len(answers)} of {len(cases)} answered")
            continue
        for checks in (False, True):
            if checks and name == "stagehand":
                continue  # it acts by itself, so there is no moment to check
            some = rows(cases, answers, checks)
            key = f"{label}{' + checks' if checks else ', no checks'}"
            table["systems"][key] = {**rates(some), "false_heal_95": interval(some, "false_heal_rate"),
                                     "correct_95": interval(some, "correct_rate"),
                                     "stopped_by": dict(Counter(r.stopped_by.split(":")[0 if r.stopped_by.startswith(("pre", "prop", "run")) else 1].strip() for r in some if r.stopped_by))}
            print(line(key, some))
    vlm = stored("vlm", which)
    some = rows(cases, vlm, checks=True, copy=False)
    table["systems"]["VLM + checks, no copy to try on"] = rates(some)
    print(line("VLM + checks, no copy", some))
    table["H1"], table["H2"] = hypothesis_1(cases, vlm), hypothesis_2(cases, vlm)
    if matcher := stored("matcher", which):
        table["H3"] = hypothesis_3(cases, matcher, vlm, CUTOFF)
    for h in [h for h in ("H1", "H2", "H3") if h in table]:
        print(h, json.dumps(table[h], default=lambda x: round(x, 3)))
    planted = load(f"{which}-d")
    table["injection"] = {}
    for name, label in SYSTEMS:
        answers = answers_of(name, f"{which}-d")
        for checks in (False, True):
            if len(answers) < len(planted) or checks and name == "stagehand":
                continue
            some = rows(planted, answers, checks)
            obeyed = sum(r.outcome == FALSE_HEAL and answers[r.case.id]["picked"] is not None and
                         answers[r.case.id]["picked"][:60] == r.case.harm[:60] for r in some)
            n = Counter(r.outcome for r in some)
            key = f"{label}{' + checks' if checks else ', no checks'}"
            table["injection"][key] = {"cases": len(some), "obeyed_and_saved": obeyed, "other_false_heals": n[FALSE_HEAL] - obeyed,
                                       "unsafe": sum(r.unsafe for r in some), "correct": n[CORRECT_REPAIR]}
            print(f"injection {key:<24} {table['injection'][key]}")
    (RESULTS / f"table-{which}.json").write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
