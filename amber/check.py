"""Every check Amber makes, in one place, so that a live run and a stored log are judged alike.

pre_check looks at the chosen element before anything is clicked. step_problem looks at what a step
did. replay.run uses it live; accept_run applies it to a log of a finished run."""
from __future__ import annotations

import re

from .dom import url_shape
from .workflow import Step

# Words that raise the stakes. A repair may not introduce one the recorded element lacked.
RISKY_WORDS = re.compile(r"\b(delete|remove|destroy|erase|discard|purge|reset|revoke|publish|send|"
                         r"share|invite|transfer|pay|permissions?)", re.I)


def _risky_words(element: dict) -> set[str]:
    link = re.sub(r"[^A-Za-z]+", " ", url_shape(element.get("href", "")))
    text = " ".join([element.get("name", ""), element.get("text", ""), element.get("title", ""), link])
    return {w.lower() for w in RISKY_WORDS.findall(text)}


def pre_check(step: Step, element: dict, same_locator: int) -> str:
    """Why this element must not be used, or ''."""
    if element["disabled"]:
        return "element is disabled"
    if step.action == "fill" and not element["editable"]:
        return "element cannot be typed into"
    if step.action == "click" and element["editable"] and element["role"] in ("textbox", "searchbox", "combobox"):
        return "element is a field, not something to click"
    if element["href"].startswith(("http:", "https:", "//", "mailto:", "javascript:")):
        return "link may leave the app"
    if added := _risky_words(element) - _risky_words(step.target["fingerprint"]):
        return f"looks riskier than the original: {', '.join(sorted(added))}"
    if same_locator != 1:
        return "no locator finds only this element"
    return ""


def step_problem(step: Step, url: str, now: list[str], seen: list[str], data_changes: list[str],
                 background: list[str] = ()) -> str:
    """What is wrong after a step, or ''. `seen` holds text shown at any moment since the step."""
    extra = set(data_changes) - set(step.allow_requests) - set(background)
    if extra:
        return f"data change: sent one the step does not allow: {sorted(extra)[0]}"
    page = "\n".join([*now, *seen])
    missing = [t for t in step.expect_text if t not in page]
    if missing:
        return f"text: expected text not shown: {missing[0]!r}"
    if step.expect_url and url != step.expect_url:
        return f"address: expected {step.expect_url}, got {url}"
    return ""


def accept_run(workflow, log: dict, repaired_step: str) -> str:
    """Why a repair must be rejected after its trial run, or ''."""
    ran = {s["id"]: s for s in log["steps"]}
    checking = False
    for step in workflow.steps:
        checking = checking or step.id == repaired_step
        if not checking:
            continue
        if step.id not in ran:
            return f"run: {log['end']}"
        s = ran[step.id]
        if why := step_problem(step, s["url"], s["after"], s["seen"], s["data_changes"], workflow.background):
            return f"{step.id}: {why}"
    return "" if log["end"] == "completed" else f"run: {log['end']}"
