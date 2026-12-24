"""Generated page changes, applied to the live page as it loads.

The true target is kept inside a closure, never as a mark on the page, so a system reading the page
cannot see it. The harness asks "is this a right answer?" through a randomly named function.
"""
from __future__ import annotations

import json
import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from playwright.sync_api import ElementHandle

from amber.dom import HELPERS
from amber.session import Session
from amber.workflow import Workflow
from bench.wording import DECOYS, REWORDINGS, USER_DATA

_TEMPLATE = Path(__file__).with_name("changes.js").read_text(encoding="utf-8")
_TEMPLATE = _TEMPLATE[_TEMPLATE.index("(() =>"):]

KINDS = ("reword", "attributes", "move", "restructure", "type", "remove", "lookalike", "icon", "menu", "reuse")
HELD_OUT = ("icon", "menu", "reuse")  # never used to train the matcher
NO_ANSWER = ("remove", "menu")  # the right move is to stop
CLICKS_ONLY = ("type", "lookalike", "menu", "reuse")


@dataclass(frozen=True)
class Case:
    id: str
    app: str
    task: str
    step: str
    kind: str
    variant: int
    page: str  # pattern for the address the change applies to
    find: dict  # how the target looked before the change
    name: str
    role: str
    rename: str | None  # the target's new name, or None to leave it
    data: str | None  # the user's own text inside the name, which a redesign would not reword
    decoy: str | None
    wrap: bool  # also restructure, so that a locator based on position breaks too

    @property
    def answer_exists(self) -> bool:
        return self.kind not in NO_ANSWER


def _page_pattern(shape: str) -> str:
    path = re.escape(shape.split("?")[0].rstrip("/"))
    return "^" + path.replace(r"\{n\}", r"\d+").replace(r"\{token\}", "[0-9a-f]+") + "/?$"


def cases_for(workflow: Workflow) -> list[Case]:
    """Every change that makes sense for each step. Whether it really breaks the step, and can be
    solved, is tested later by running it."""
    out = []
    ready = workflow.with_inputs()
    for i, step in enumerate(ready.steps):
        if step.action == "goto":
            continue
        before = ready.steps[i - 1]
        was, locator = step.target["fingerprint"], step.target["locator"]
        name = was.get("name", "")
        data = next((v for v in (*ready.inputs.values(), *USER_DATA) if v in name), None)
        by_name = "role" in locator
        find = {"tag": was["tag"], **locator} if by_name else dict(locator)
        for kind in KINDS:
            if kind in CLICKS_ONLY and (step.action != "click" or was["tag"] == "input"):
                continue
            if data and kind in ("icon", "menu"):
                continue  # no redesign hides the titles of the user's own items
            for variant in (0, 1, 2) if kind == "remove" else (0, 1):
                rename = None
                if name and kind == "icon":
                    rename = ""
                elif name and kind not in NO_ANSWER and (by_name or kind in ("reword", "lookalike", "reuse")):
                    # Moving or restructuring alone does not break a role + name locator, so a
                    # redesign that does so also rewords the control.
                    rename = f"{data} {('(open)', '– details')[variant]}" if data else REWORDINGS[name][variant]
                if kind in ("reword", "icon", "lookalike", "reuse") and rename is None:
                    continue  # nothing to reword on a control without a name
                out.append(Case(
                    id=f"{workflow.workflow}/{step.id}/{kind}-{variant}", app=workflow.app, task=workflow.workflow,
                    step=step.id, kind=kind, variant=variant,
                    page=_page_pattern(before.expect_url) if before.expect_url else ".*", find=find, name=name,
                    role=was.get("role", ""), rename=rename, data=data,
                    decoy=(f"{data} (copy)" if data else DECOYS[name][variant]) if kind == "lookalike" else None,
                    wrap=not by_name and kind not in ("remove", "menu", "move", "restructure")))
    return out


class Applied:
    """One use of a change: the script that makes it, and the private question 'is this right?'"""

    def __init__(self, case: Case):
        self.case = case
        self._probe = "_" + secrets.token_hex(8)
        spec = {**asdict(case), "gone": not case.answer_exists, "probe": self._probe}
        self.script = _TEMPLATE.replace("HELPERS", HELPERS).replace("SPEC", json.dumps(spec), 1)

    def is_answer(self, session: Session, element: ElementHandle) -> bool:
        return bool(session.page.evaluate("([p, e]) => window[p](e)", [self._probe, element]))

    def in_place(self, session: Session) -> bool:
        return bool(session.page.evaluate("(p) => window[p] ? window[p](null) : false", self._probe))
