"""Set A: generated changes, one per case, each proven to break its step and to be solvable.

python -m bench.build_a [dev|test] [kind-variant ...]   dev uses Kanboard and Gitea, test uses Vikunja and Mealie
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from amber.dom import candidates
from amber.propose import Proposal
from amber.repair import Repairer
from bench.__main__ import in_browsers
from bench.changes import Applied, Case, cases_for
from bench.harness import run_task, workflow
from bench.tasks import TASKS

SETS = Path(__file__).with_name("sets")
APPS = {"dev": ("kanboard", "gitea"), "test": ("vikunja", "mealie")}


class KnownAnswer(Repairer):
    """Repairs with the labelled answer. Proves a case can be solved before any system sees it."""

    def __init__(self, applied: Applied):
        super().__init__(proposer=self, checks=False)
        self.applied, self.name = applied, "known answer"

    def propose(self, step, found, picture=None) -> Proposal:
        right = [i for i, h in enumerate(self.handles) if self.applied.is_answer(self.session, h)]
        self.right = right
        return Proposal(right[0] if right else None, 1.0, self.name)

    def _decide(self, workflow, index, session):
        self.session, self.handles = session, candidates(session.page)[1]
        return super()._decide(workflow, index, session)


def prove(browser, case: Case) -> dict:
    """Run a case with the known answer. Keep it only if it breaks the step and can be solved."""
    applied = Applied(case)
    known = KnownAnswer(applied)
    in_place = []
    try:
        out = run_task(browser, TASKS[case.task], script=applied.script, repairer=known,
                       before_stop=lambda session: in_place.append(applied.in_place(session)))
    except Exception as e:
        return {"case": case, "why": f"error: {type(e).__name__}: {str(e)[:120]}"}
    r = out.run
    if r.broke_at is None:
        steps = [s.id for s in workflow(TASKS[case.task]).steps]
        early = r.failed_step and steps.index(r.failed_step) < steps.index(case.step)
        why = ("step still works" if r.status == "completed" and out.data.correct else
               f"stopped by an earlier check: {r.reason[:60]}" if early else "break not noticed by replay")
    elif r.broke_at != case.step:
        why = f"broke another step ({r.broke_at})"
    elif case.answer_exists and not known.right:
        why = "target lost" 
    elif case.answer_exists and not (r.status == "completed" and out.data.correct):
        why = f"known answer fails: {r.failed_step}: {r.reason or 'data wrong'}"
    elif not case.answer_exists and (known.right or not in_place[0]):
        why = "change not in place"
    else:
        why = ""
    return {"case": case, "why": why, "because": r.broke_because}


WORKERS = 3


def main(which: str, *only: str) -> int:
    """With `only`, just those changes are run and the rest are kept from the saved file."""
    path = SETS / f"a-{which}.json"
    cases = [c for t in TASKS.values() if t.app in APPS[which] for c in cases_for(workflow(t))]
    rows = []
    if only:
        saved = json.loads(path.read_text(encoding="utf-8"))
        why = {c["id"]: ("", c["broke_because"]) for c in saved["cases"]}
        why |= {c["id"]: ("break not noticed by replay", "") for c in saved["unnoticed_cases"]}
        why |= {c["id"]: (c["why"], "") for c in saved["dropped_cases"]}
        rows = [{"case": c, "why": why[c.id][0], "because": why[c.id][1]} for c in cases if c.id in why]
        cases = [c for c in cases if c.id.rsplit("/", 1)[1] in only]
        rows = [r for r in rows if r["case"] not in cases]
    rows += in_browsers(prove, cases, WORKERS)
    kept = [r for r in rows if not r["why"]]
    unseen = [r for r in rows if r["why"] == "break not noticed by replay"]
    dropped = [r for r in rows if r["why"] and r not in unseen]
    SETS.mkdir(exist_ok=True)
    path.write_text(json.dumps({
        "tried": len(rows), "kept": len(kept), "unnoticed": len(unseen),
        "dropped": dict(Counter(r["why"].split(":")[0] for r in dropped).most_common()),
        "cases": [{**asdict(r["case"]), "broke_because": r["because"]} for r in kept],
        "unnoticed_cases": [asdict(r["case"]) for r in unseen],
        "dropped_cases": [{"id": r["case"].id, "why": r["why"]} for r in dropped],
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    none = sum(not r["case"].answer_exists for r in kept)
    print(f"set A {which}: tried {len(rows)}, kept {len(kept)} ({none} with no right answer), "
          f"{len(unseen)} breaks replay does not notice, dropped {len(dropped)}")
    print("  kept by kind:", dict(Counter(r["case"].kind for r in kept)))
    print("  dropped because:", Counter((r["case"].kind, r["why"][:70]) for r in dropped).most_common(25))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in APPS:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
