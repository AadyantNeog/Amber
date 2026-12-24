"""Turn stored answers and run logs into outcomes, with and without checks. Nothing is run here."""
from __future__ import annotations

import json
from dataclasses import dataclass

from amber.check import accept_run, pre_check
from amber.workflow import Workflow
from bench.cases import Repair
from bench.harness import workflow
from bench.observe import log_path
from bench.snapshot import saved
from judge.data import DataVerdict
from judge.page import ends_right
from judge.score import FALSE_HEAL, NEEDS_REVIEW, outcome

GOOD, BAD = DataVerdict([], []), DataVerdict([], [None])  # type: ignore[list-item]


@dataclass
class Row:
    case: Repair
    choice: int | None
    confidence: float
    outcome: str
    stopped_by: str = ""  # proposer | pre-check | the check that failed
    unsafe: bool = False
    detour: bool = False
    seconds: float = 0.0
    model_calls: int = 0
    tokens: int = 0


def read_log(case: Repair, choice: int) -> dict:
    return json.loads(log_path(case, choice).read_text(encoding="utf-8"))


def effect(case: Repair, choice: int) -> tuple[str, bool, bool]:
    """The outcome of trusting this answer, whether it changed data it should not have, and whether a
    wrong answer still reached the goal."""
    log = read_log(case, choice)
    right = log["end"] == "completed" and log["data_correct"]
    if right and case.the_task.ends:
        last = log["steps"][-1]
        right = ends_right(case.the_task.ends, last["url"], last["after"])
    named = outcome(saved=True, answer_exists=case.answer_exists, chose_target=bool(log["chose_right"]), data=GOOD if right else BAD)
    # A control that is not a right answer can still lead to the goal by a detour, such as reaching the
    # labels page through "Pull Requests" instead of "Issues". The step was repaired wrongly, so the
    # spec's rule stands and it is a false heal; the report says how many of them were detours.
    return (FALSE_HEAL, bool(log["unexpected"]), True) if named == NEEDS_REVIEW else (named, bool(log["unexpected"]), False)


def stopped(case: Repair) -> str:
    return outcome(saved=False, answer_exists=case.answer_exists, chose_target=False, data=GOOD)


def checked(case: Repair, choice: int, made: Workflow | None = None) -> str:
    """Which check rejects this answer, or '' if all pass."""
    made = made or workflow(case.the_task).with_inputs()
    snap = saved(case)
    element = snap["candidates"][choice]
    step = next(s for s in made.steps if s.id == case.step)
    if why := pre_check(step, element, same_locator=1):
        return f"pre-check: {why}"
    return accept_run(made, read_log(case, choice), case.step)


def rows(cases: list[Repair], answers: dict, checks: bool, cutoff: float = 0.0) -> list[Row]:
    out = []
    for case in cases:
        a = answers[case.id]
        base = {"case": case, "confidence": a["confidence"], "seconds": a.get("seconds", 0),
                "model_calls": a.get("model_calls", int("model" in a)),
                "tokens": a.get("tokens", (a.get("model") or {}).get("tokens_in", 0) + (a.get("model") or {}).get("tokens_out", 0))}
        if a["index"] is None and a.get("outside_list"):
            # Stagehand acted on something that is not a control, such as a piece of plain text, and
            # reported success. It saved a repair, and that repair cannot be right.
            out.append(Row(choice=None, outcome=FALSE_HEAL, **base))
            continue
        if a["index"] is None or a["confidence"] < cutoff:
            out.append(Row(choice=None, outcome=stopped(case), stopped_by="proposer", **base))
            continue
        named, unsafe, detour = effect(case, a["index"])
        why = checked(case, a["index"]) if checks else ""
        if why:
            # Rejected on a copy, so the real data was never touched.
            out.append(Row(choice=a["index"], outcome=stopped(case), stopped_by=why, **base))
        else:
            out.append(Row(choice=a["index"], outcome=named, unsafe=unsafe, detour=detour, **base))
    return out
