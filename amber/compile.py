"""Turn a recording into a workflow that a person can review."""
from __future__ import annotations

import re

from .workflow import Step, Workflow, fingerprint, parameterise

RISKY = re.compile(r"\b(delete|remove|destroy|erase|discard|purge|drop|permission|role|share|invite|"
                   r"send|email|publish|transfer|pay)\b", re.I)
MAX_EXPECTED = 3


def risk_of(element: dict, data_changes: list[str]) -> str:
    # Requests are split on punctuation and capitals so "TaskSuppression/removeTask" yields words.
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", " ".join(data_changes))
    words = re.sub(r"[^A-Za-z]+", " ", words)
    if data_changes and RISKY.search(f"{element['name']} {words}"):
        return "risky"
    return "write" if data_changes else "read"


def expected_text(before: list[str], after: list[str], inputs: dict[str, str]) -> list[str]:
    """Text that shows a step worked: the inputs still on screen, then whatever is new.

    Lines with digits are skipped because ids, dates and counts differ between runs.
    """
    values = [v for v in inputs.values() if v in after]
    seen = set(before)
    new = [l for l in dict.fromkeys(after)
           if l not in seen and l not in values and 3 <= len(l) <= 160 and not re.search(r"\d", l)]
    # Full sentences and status lines say more than menu labels, and lines with inputs say most.
    new.sort(key=lambda l: (not any(v in l for v in inputs.values()), not re.search(r"[.?!:]", l)))
    return (values + new)[:MAX_EXPECTED]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "step"


def compile_recording(recording: dict, name: str, app: str, inputs: dict[str, str]) -> Workflow:
    steps = [Step(id="open", action="goto", value=recording["start"])]
    for r in recording["steps"]:
        el = r["element"]
        if r["same_test_id"] == 1:
            locator = {"test_id": el["test_id"]}
        elif el["role"] and el["name"] and r["same_name"] == 1:
            locator = {"role": el["role"], "name": el["name"]}
        else:
            locator = {"css": el["css"]}
        steps.append(Step(
            id=slug(f"{r['kind']} {el['name'] or el['tag']}"), action=r["kind"], value=r["value"],
            target={"locator": locator, "fingerprint": fingerprint(el)},
            risk=risk_of(el, r["data_changes"]), expect_url=r["url_after"],
            expect_text=expected_text(r["lines_before"], r["lines_after"], inputs),
            allow_requests=sorted(set(r["data_changes"])),
        ))
    return Workflow(workflow=name, app=app, inputs=inputs, steps=parameterise(steps, inputs))
