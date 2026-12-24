"""One shape for every repair case, whichever set it comes from.

A case is a workflow, an app version, perhaps a page change, and the step that is broken. Only
development apps are served unless the test apps are asked for by name, and only `final` asks.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from amber.dom import describe, locate
from amber.workflow import Workflow, fingerprint
from bench.apps.catalog import APPS
from bench.changes import Applied, Case, cases_for
from bench.harness import workflow
from bench.tasks import TASKS, Task

SETS = Path(__file__).with_name("sets")
DEV = ("kanboard", "gitea")


@dataclass(frozen=True)
class Repair:
    id: str
    source: str  # a (generated) or b (real upgrade)
    task: str
    step: str
    version: str
    kind: str  # the change, or "upgrade"
    answer_exists: bool
    change: Case | None = None
    answers: tuple = ()  # set b: locators of right answers
    fills: dict = field(default_factory=dict, hash=False)  # set b: other broken steps -> right locator

    @property
    def app(self) -> str:
        return TASKS[self.task].app

    @property
    def key(self) -> str:
        return self.id.replace("/", "__")

    @property
    def the_task(self) -> Task:
        return TASKS[self.task]


def load(which: str = "dev") -> list[Repair]:
    """`which` is dev or test. Set B joins set A; the two are told apart by `source`."""
    made = {c.id: c for t in TASKS.values() for c in cases_for(workflow(t))}
    out = [Repair(c["id"], "a", c["task"], c["step"], APPS[c["app"]].base, c["kind"], made[c["id"]].answer_exists, made[c["id"]])
           for c in json.loads((SETS / f"a-{which}.json").read_text(encoding="utf-8"))["cases"]]
    real = json.loads((SETS / "b.json").read_text(encoding="utf-8"))["cases"]
    for c in real:
        if (c["app"] in DEV) != (which == "dev") or c["false_alarm"]:
            continue
        others = {o["step"]: o["answers"][0] for o in real
                  if (o["task"], o["version"]) == (c["task"], c["version"]) and o["step"] != c["step"] and o["answers"]}
        out.append(Repair(c["id"], "b", c["task"], c["step"], c["version"], "upgrade", bool(c["answers"]),
                          answers=tuple(json.dumps(a) for a in c["answers"]), fills=others))
    return out


class Scene:
    """What the harness needs to run one case: the page change, and which elements are right."""

    def __init__(self, case: Repair):
        self.case = case
        self.applied = Applied(case.change) if case.change else None
        self.script = self.applied.script if self.applied else None

    def right(self, session, handles: list) -> list[int]:
        if self.applied:
            return [i for i, h in enumerate(handles) if self.applied.is_answer(session, h)]
        out = []
        for a in self.case.answers:
            for hit in locate(session.page, json.loads(a)).element_handles():
                out += [i for i, h in enumerate(handles) if i not in out and h.evaluate("(x, y) => x === y", hit)]
        return sorted(out)

    def prepared(self, session, made: Workflow, index: int) -> Workflow:
        """Set B: swap in the right locator for another step that the same upgrade broke."""
        step = made.steps[index]
        if step.id not in self.case.fills:
            return made
        locator = self.case.fills[step.id]
        steps = list(made.steps)
        steps[index] = replace(step, target={"locator": locator, "fingerprint": fingerprint(
            describe(locate(session.page, locator).first))})
        return replace(made, steps=steps)
