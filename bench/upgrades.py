"""Development evidence for the checks: real upgraded pages, with right and wrong controls used on them.

python -m bench.upgrades      run them (Kanboard and Gitea only, every upgrade tried in milestone 1b)

Real breaks are too few to design checks with: five on the development apps. So every step of every
development workflow is treated as if it had needed a repair, on each newer version. The right
control should be accepted and the wrong ones refused.
"""
from __future__ import annotations

import json
import random
import sys

from amber.dom import candidates
from amber.propose import similarity
from amber.replay import act, find
from bench.__main__ import in_browsers
from bench.apps.catalog import APPS
from bench.build_b import answer_for
from bench.cases import DEV, Repair, Scene
from bench.harness import app_session, workflow
from bench.observe import observe
from bench.observe_all import WORKERS
from bench.snapshot import FOLDER
from bench.tasks import TASKS

WRONG = 4  # wrong controls tried per step: the two most alike, and two at random


def cases() -> list[Repair]:
    out = []
    for t in TASKS.values():
        if t.app not in DEV:
            continue
        made = workflow(t).with_inputs()
        for version in APPS[t.app].upgrades:
            answers = {s.id: answer_for(t.name, s.id, version) or [s.target["locator"]] for s in made.steps if s.target}
            for step, right in answers.items():
                out.append(Repair(f"{t.name}/{step}/{version}/as-if", "as-if", t.name, step, version, "upgrade", True,
                                  answers=tuple(json.dumps(a) for a in right),
                                  fills={s: a[0] for s, a in answers.items()
                                         if s != step and answer_for(t.name, s, version)}))
    return out


def capture(browser, case: Repair) -> str:
    path = FOLDER / f"{case.key}.json"
    if path.exists():
        return ""
    scene = Scene(case)
    with app_session(browser, case.app, case.version) as (_, session):
        made = workflow(case.the_task).with_inputs()
        for i, step in enumerate(made.steps):
            element = None
            if step.action != "goto":
                if step.id == case.step:
                    session.settle()
                    found, handles = candidates(session.page)
                    right = scene.right(session, handles)
                    if not right:
                        return f"{case.id}: right control not found"
                    was = step.target["fingerprint"]
                    others = sorted((j for j in range(len(found)) if j not in right and not found[j]["disabled"]),
                                    key=lambda j: -similarity(was, found[j]))
                    rng = random.Random(case.id)
                    wrong = others[:WRONG // 2] + rng.sample(others[WRONG // 2:], min(WRONG // 2, max(len(others) - WRONG // 2, 0)))
                    path.write_text(json.dumps({
                        "id": case.id, "why": "as if", "right": right, "tries": [right[0], *wrong], "candidates": found,
                        "step": {"id": step.id, "action": step.action, "value": step.value, "fingerprint": was},
                    }, ensure_ascii=False), encoding="utf-8")
                    return ""
                made = scene.prepared(session, made, i)
                step = made.steps[i]
                element, why = find(session, step)
                if element is None:
                    return f"{case.id}: {step.id}: {why}"
            act(session, step, element)
    return f"{case.id}: step not reached"


def attempt(browser, job) -> str:
    try:
        observe(browser, job)
        return ""
    except Exception as e:
        return f"{job[0].id} {job[1]}: {type(e).__name__}: {str(e)[:150]}"


def main() -> int:
    every = cases()
    print("\n".join(p for p in in_browsers(capture, every, WORKERS) if p))
    jobs = []
    for c in every:
        path = FOLDER / f"{c.key}.json"
        if path.exists():
            snap = json.loads(path.read_text(encoding="utf-8"))
            jobs += [(c, i, snap["candidates"][i]) for i in snap["tries"]]
    problems = [p for p in in_browsers(attempt, jobs, WORKERS) if p]
    print(f"{len(every)} steps, {len(jobs) - len(problems)} of {len(jobs)} runs logged")
    print("\n".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
