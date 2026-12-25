"""Is the answer key itself right? Run a workflow on an unbroken app, slowly and quickly, and judge it.

python -m bench.unbroken [task] [how many of each]

Nothing is broken and nothing repaired, so every run should be judged right. Written after the final
test, when Vikunja turned out to rewrite an empty description about a second after a task is opened.
"""
from __future__ import annotations

import sys

from amber.replay import act, find
from bench.__main__ import in_browsers
from bench.apps.catalog import APPS
from bench.harness import app_session, judge_data, workflow
from bench.observe import lines_over_time
from bench.tasks import TASKS


def once(browser, job) -> tuple[str, bool, list[str]]:
    name, slowly = job
    task, version = TASKS[name], APPS[TASKS[name].app].base
    with app_session(browser, task.app, version) as (inst, session):
        for step in workflow(task).with_inputs().steps:
            element, why = (None, "") if step.action == "goto" else find(session, step)
            if why:
                return "slow" if slowly else "fast", False, [f"{step.id}: {why}"]
            act(session, step, element)
            lines_over_time(session) if slowly else session.settle()
        session.settle()
        verdict = judge_data(inst, session, task, version)
    return "slow" if slowly else "fast", verdict.correct, [str(c)[:300] for c in verdict.unexpected]


def main(name: str = "", each: str = "2") -> int:
    jobs = [(n, slowly) for n in ([name] if name else TASKS) for slowly in (True, False) for _ in range(int(each))]
    results = in_browsers(once, jobs, 3)
    for (task, _), (pace, right, why) in zip(jobs, results):
        if not right:
            print(f"{task} {pace}: judged WRONG {why}")
    print(f"{sum(r[1] for r in results)} of {len(results)} unbroken runs judged right")
    return not all(r[1] for r in results)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
