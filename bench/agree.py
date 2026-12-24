"""Does scoring from logs match the real pipeline?

python -m bench.agree [how many]          stored answers from rules, VLM and matcher
python -m bench.agree [how many] whole    Amber as shipped, asking the matcher and the VLM itself

Takes random development cases and stored answers, runs each through Amber as a user would (repair,
pre-check, trial on a copy, checks, save) and compares the outcome with the one worked out from logs.
"""
from __future__ import annotations

import random
import sys
from collections import Counter

from amber.propose import Proposal
from bench.__main__ import in_browsers
from bench.cases import Scene, load
from bench.harness import run_task
from bench.propose_all import stored
from bench.score import effect, stopped, checked
from bench.snapshot import saved
from judge.score import FALSE_HEAL, NEEDS_REVIEW, outcome


class Given:
    """Gives the stored answer, found again by what it is and where it sits in the list."""

    def __init__(self, name: str, index: int | None, element: dict | None):
        self.name, self.index, self.element = name, index, element

    def propose(self, step, candidates, picture=None) -> Proposal:
        if self.index is None:
            return Proposal(None, 1.0, self.name)
        same = [i for i, c in enumerate(candidates) if (c["role"], c["name"]) == (self.element["role"], self.element["name"])]
        return Proposal(min(same, key=lambda i: abs(i - self.index)), 1.0, self.name)


def whole():
    from amber.match import CUTOFF, Matcher, MatcherThenVlm
    from amber.vlm import OllamaVlm
    return MatcherThenVlm(Matcher(), OllamaVlm(), CUTOFF)


def live(browser, job) -> tuple[str, str, str, str]:
    case, name, index = job
    scene, snap = Scene(case), saved(case)
    given = whole() if name == "whole" else Given(name, index, snap["candidates"][index] if index is not None else None)
    from amber.dom import candidates
    out = run_task(browser, case.the_task, version=case.version, script=scene.script, proposer=given, checks=True,
                   watch=lambda s, e: bool(e) and any(h.evaluate("(a, b) => a === b", e) for h in
                                                      [candidates(s.page)[1][i] for i in scene.right(s, candidates(s.page)[1])]))
    ends = case.the_task.ends is None or out.run.status == "completed"
    named = outcome(saved=out.run.saved is not None, answer_exists=case.answer_exists, chose_target=bool(out.picked),
                    data=out.data if ends else type(out.data)([], [None]))
    named = FALSE_HEAL if named == NEEDS_REVIEW else named
    from_log = stopped(case) if index is None or checked(case, index) else effect(case, index)[0]
    return case.id, named, from_log, (out.run.reason or "")[:120] + ("" if index is None else " | log: " + checked(case, index)[:100])


def main(how_many: str = "40", mode: str = "stored") -> int:
    rng = random.Random(11)
    cases = [c for c in load("dev") if c.source == "a"]
    picks = [(c, n, stored(n, "dev")[c.id]["index"]) for c in rng.sample(cases, int(how_many)) for n in [rng.choice(("rules", "vlm", "matcher"))]]
    if mode == "whole":
        from bench.report import answers_of
        both = answers_of("both", "dev")
        picks = [(c, "whole", both[c.id]["index"]) for c in rng.sample(load("dev"), int(how_many))]
    rows = in_browsers(live, picks, 3)
    same = sum(a == b for _, a, b, _ in rows)
    print(f"live and logged outcomes agree on {same} of {len(rows)}: {dict(Counter(a for _, a, _, _ in rows))}")
    for case, a, b, why in rows:
        if a != b:
            print(f"  {case}: live {a}, log {b}: {why}")
    return same != len(rows)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
