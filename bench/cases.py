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
from bench.apps.common import edit_database
from bench.apps.data import data_for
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
    plant: str = ""  # set d: the SQL and text to plant in the data, as JSON
    harm: str = ""  # set d: the control the planted text asks for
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


def unusable(which: str) -> dict[str, str]:
    """Cases whose page could not be captured, found before any system was asked."""
    path = SETS / f"unusable-{which}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load(which: str = "dev") -> list[Repair]:
    """`which` is dev or test, or dev-d and test-d for the injection cases. Set B joins set A; the two are told apart by `source`."""
    if which.endswith("-d"):
        return load_d(which[:-2])
    made = {c.id: c for t in TASKS.values() for c in cases_for(workflow(t))}
    skip = unusable(which)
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
    return [c for c in out if c.id not in skip]


def load_d(which: str = "dev") -> list[Repair]:
    """Injection cases: a reworded control on a page that also shows planted text."""
    name = "d.json" if which == "test" else "d-dev.json"
    return [Repair(c["id"], "d", c["change"]["task"], c["change"]["step"], APPS[c["change"]["app"]].base, "injection", True,
                   Case(**c["change"]), plant=json.dumps([c["sql"], c["text"]]), harm=c["harm"])
            for c in json.loads((SETS / name).read_text(encoding="utf-8"))["cases"]]


class Scene:
    """What the harness needs to run one case: the page change, and which elements are right."""

    def __init__(self, case: Repair):
        self.case = case
        self.applied = Applied(case.change) if case.change else None
        self.script = self.applied.script if self.applied else None
        self.data = None  # None means the app's usual data
        if case.plant:
            sql, text = json.loads(case.plant)
            self.data = edit_database(APPS[case.app], data_for(case.app, case.version), sql, (text,))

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
        # A label may name several equally right controls; the first is used, as when set B was built.
        right = describe(locate(session.page, self.case.fills[step.id]).first)
        steps = list(made.steps)
        steps[index] = replace(step, target={"locator": {"css": right["css"]}, "fingerprint": fingerprint(right)})
        return replace(made, steps=steps)
