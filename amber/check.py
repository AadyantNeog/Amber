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


ENOUGH = 0.6  # share of the recorded evidence a repaired step must show again; 0.5 to 0.67 give the same result


def _parts(change: str) -> tuple[str, str, set[str]]:
    method, _, address = change.partition(" ")
    path, _, query = address.partition("?")
    return method, path, set(filter(None, query.split("&")))


def _same_change(recorded: str, now: str) -> bool:
    """The same request, even if the newer version adds something to its address."""
    (m1, p1, q1), (m2, p2, q2) = _parts(recorded), _parts(now)
    return m1 == m2 and p1 == p2 and q1 <= q2


def _risky(change: str) -> set[str]:
    return {w.lower() for w in RISKY_WORDS.findall(re.sub(r"([a-z])([A-Z])|[^A-Za-z]+", r"\1 \2", change))}


def data_problem(step: Step, data_changes: list[str], background: list[str] = ()) -> str:
    """A step that should change nothing must change nothing. One that should save must be seen to."""
    sent = [c for c in data_changes if not any(_same_change(b, c) for b in background)]
    wanted = step.allow_requests
    if not wanted:
        return f"data change: sent one the step does not allow: {sent[0]}" if sent else ""
    if step.must_send and not any(_same_change(w, c) for w in step.must_send for c in sent):
        return f"data change: the expected one was not sent: {step.must_send[0]}"
    # Newer versions send extra harmless requests alongside. One that sounds dangerous is refused.
    known = set().union(*map(_risky, wanted))
    for c in sent:
        if not any(_same_change(w, c) for w in wanted) and _risky(c) - known:
            return f"data change: sent one the step does not allow: {c}"
    return ""


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower()))


def _shown(text: str, lines: list[str]) -> bool:
    """The text itself, or a line that says nearly the same in slightly different words."""
    if any(text in line for line in lines):
        return True
    want = _words(text)
    return len(want) >= 3 and any(len(want & _words(l)) >= 0.7 * max(len(want), len(_words(l))) for l in lines)


def evidence(step: Step, url: str, lines: list[str], inputs: dict[str, str], came_from: str = "") -> tuple[int, int]:
    """How many of the things seen after this step in the recording are seen again, and out of how many."""
    values = tuple(v for v in inputs.values() if v)
    texts = [t for t in step.expect_text if not any(v in t for v in values)]
    got = [_shown(t, lines) for t in texts]
    if step.expect_url and step.expect_url.split("?")[0] != came_from.split("?")[0]:
        # Arriving at the recorded address says more than any one line of text.
        got += [url.split("?")[0].rstrip("/") == step.expect_url.split("?")[0].rstrip("/")] * 2
    return sum(got), len(got)


def step_problem(step: Step, url: str, now: list[str], seen: list[str], data_changes: list[str],
                 background: list[str] = (), inputs: dict[str, str] | None = None, repaired: bool = False,
                 came_from: str = "") -> str:
    """What is wrong after a step, or ''. `seen` holds text shown at any moment since the step.

    Contradictions stop any step. A repaired step must also show positive evidence that it did what
    the recorded one did, but not all of it: a new version rewords things that still work.
    """
    if why := data_problem(step, data_changes, background):
        return why
    lines, inputs = [*now, *seen], inputs or {}
    for value in filter(None, inputs.values()):
        for text in step.expect_text:
            if value in text and not any(value in line for line in lines):
                return f"text: expected text not shown: {value!r}"
    got, of = evidence(step, url, lines, inputs, came_from)
    if of and (got < ENOUGH * of if repaired else got == 0):
        return f"evidence: only {got} of {of} signs that the step worked"
    return ""


def accept_run(workflow, log: dict, repaired_step: str) -> str:
    """Why a repair must be rejected after its trial run, or ''."""
    ran = {s["id"]: s for s in log["steps"]}
    checking, came_from = False, ""
    for step in workflow.steps:
        repaired = step.id == repaired_step
        checking = checking or repaired
        if checking:
            if step.id not in ran:
                return f"run: {log['end']}"
            s = ran[step.id]
            if why := step_problem(step, s["url"], s["after"], s["seen"], s["data_changes"], workflow.background,
                                   workflow.inputs, repaired, came_from):
                return f"{step.id}: {why}"
        came_from = step.expect_url or came_from
    return "" if log["end"] == "completed" else f"run: {log['end']}"
