"""Is the answer key itself right? Run a workflow on an unbroken app at several speeds, and judge it.

python -m bench.unbroken [seconds between steps ...]     0, 1 and 8 if not given

Nothing is broken and nothing repaired, so every run should be judged right. Written after the final
test, when Vikunja turned out to rewrite an empty description about a second after a task is opened.
The long pause matters too: a page stays open that long while a repair is tried on a copy.
"""
from __future__ import annotations

import sys

from amber.replay import act, find
from bench.__main__ import in_browsers
from bench.apps.catalog import APPS
from bench.harness import app_session, judge_data, workflow
from bench.tasks import TASKS


def once(browser, job) -> tuple[str, float, bool, list[str]]:
    name, pause = job
    task, version = TASKS[name], APPS[TASKS[name].app].base
    with app_session(browser, task.app, version) as (inst, session):
        for step in workflow(task).with_inputs().steps:
            element, why = (None, "") if step.action == "goto" else find(session, step)
            if why:
                return name, pause, False, [f"{step.id}: {why}"]
            act(session, step, element)
            session.settle()
            session.page.wait_for_timeout(1000 * pause)
        verdict = judge_data(inst, session, task, version)
    return name, pause, verdict.correct, [str(c)[:300] for c in verdict.unexpected]


def main(*pauses: str) -> int:
    jobs = [(name, float(p)) for p in pauses or ("0", "1", "8") for name in TASKS]
    results = in_browsers(once, jobs, 4)
    for name, pause, right, why in results:
        if not right:
            print(f"{name}, {pause:g} s between steps: judged WRONG {why}")
    print(f"{sum(r[2] for r in results)} of {len(results)} unbroken runs judged right")
    return not all(r[2] for r in results)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
