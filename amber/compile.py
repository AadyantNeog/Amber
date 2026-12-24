"""Turn a recording into a workflow that a person can review."""
from __future__ import annotations

import re

from .workflow import Step, Workflow, fingerprint, parameterise

RISKY = re.compile(r"\b(delete|remove|destroy|erase|discard|purge|drop|permission|role|share|invite|"
                   r"send|email|publish|transfer|pay)\b", re.I)
MAX_EXPECTED = 6


def risk_of(element: dict, data_changes: list[str]) -> str:
    # Requests are split on punctuation and capitals so "TaskSuppression/removeTask" yields words.
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", " ".join(data_changes))
    words = re.sub(r"[^A-Za-z]+", " ", words)
    if data_changes and RISKY.search(f"{element['name']} {words}"):
        return "risky"
    return "write" if data_changes else "read"


# Text that depends on when it is read, not on what was done.
TIMED = re.compile(r"\d|\b(ago|just now|morning|afternoon|evening|night|today|tomorrow|yesterday)\b", re.I)


def expected_text(before: list[str], after: list[str], inputs: dict[str, str], controls: list[str] = ()) -> list[str]:
    """Text that shows a step worked: the inputs still on screen, then whatever is new.

    Lines with digits or time words are skipped because ids, dates and counts differ between runs.
    Labels of controls are skipped too: rewording the next button does not mean this step failed.
    """
    # The user's own item often sits inside a longer line, such as "Order firewood #2".
    values = [v for v in inputs.values() if any(v in l for l in after)]
    seen = set(before)
    labels = {c.lower() for c in controls}
    new = [l for l in dict.fromkeys(after)
           if l not in seen and l not in values and 3 <= len(l) <= 160 and not TIMED.search(l)
           and l.lower() not in labels]
    # Full sentences and status lines say more than menu labels, and lines with inputs say most.
    new.sort(key=lambda l: (not any(v in l for v in inputs.values()), not re.search(r"[.?!:]", l)))
    return (values + new)[:MAX_EXPECTED]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "step"


def compile_recording(recording: dict, name: str, app: str, inputs: dict[str, str],
                      background: tuple[str, ...] = ()) -> Workflow:
    recording = {**recording, "steps": [
        {**r, "data_changes": [c for c in r["data_changes"] if c not in background]} for r in recording["steps"]]}
    steps = [Step(id="open", action="goto", value=recording["start"])]
    for r in recording["steps"]:
        el = r["element"]
        steps.append(Step(
            id=slug(f"{r['kind']} {el['name'] or el['tag']}"), action=r["kind"], value=r["value"],
            target={"locator": r["locators"][0], "fingerprint": fingerprint(el)},
            risk=risk_of(el, r["data_changes"]), expect_url=r["url_after"],
            expect_text=expected_text(r["lines_before"], r["lines_after"], inputs, r["controls_after"]),
            allow_requests=sorted(set(r["data_changes"])),
            must_send=sorted(set(r["saves"]) & set(r["data_changes"])),
        ))
    for i, step in enumerate(steps):  # two clicks on "Create" still need different ids
        if n := sum(s.id == step.id for s in steps[:i]):
            step.id += f"-{n + 1}"
    return Workflow(workflow=name, app=app, inputs=inputs, steps=parameterise(steps, inputs),
                    background=list(background))


def _fill(text: str, inputs: dict[str, str]) -> str:
    for name, value in inputs.items():
        text = text.replace(f"${{{name}}}", value)
    return text


def prove(workflow: Workflow, recording: dict, session) -> list[str]:
    """Replay on unchanged copies until it passes, and return the steps that had to be adjusted.

    Where a way of finding an element does not work in practice, move to the next one. Where an
    expected text does not come back, drop it: it was only passing by ("Loading", "Nothing here yet").
    """
    from .replay import run

    moved = []
    choices = {step.id: r["locators"][1:] for step, r in zip(workflow.steps[1:], recording["steps"])}
    while True:
        with session() as s:
            result = run(workflow, s, thorough=True)
        for step in workflow.steps:
            if gone := result.unseen.get(step.id):
                step.expect_text = [t for t in step.expect_text if _fill(t, workflow.inputs) not in gone]
        if result.status == "completed":
            return moved
        step = next(x for x in workflow.steps if x.id == result.failed_step)
        if not result.reason.startswith("locator matches") or not choices.get(step.id):
            raise ValueError(f"recording does not replay: {step.id}: {result.reason}")
        step.target["locator"] = choices[step.id].pop(0)
        moved.append(step.id)
