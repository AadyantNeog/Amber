"""Run a workflow with no AI calls, stopping (or asking for a repair) when a step breaks."""
from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass, field

from playwright.sync_api import ElementHandle, Error, TimeoutError

from .check import step_problem
from .dom import describe, locate, text_lines, url_shape
from .session import Session
from .workflow import Step, Workflow

FIND_SECONDS = 2.0
EXPECT_SECONDS = 4.0


@dataclass
class Result:
    status: str = "completed"  # completed | stopped
    reason: str = ""
    failed_step: str | None = None
    broke_at: str | None = None  # the step that needed a repair, if any
    broke_because: str = ""
    decision: object | None = None  # repair.Decision
    saved: Workflow | None = None
    unseen: dict[str, list[str]] = field(default_factory=dict)  # step -> recorded texts that never came back
    seconds: float = 0.0
    step_seconds: dict[str, float] = field(default_factory=dict)


def resembles(element: dict, recorded: dict) -> str:
    """Why a located element is probably not the recorded one, or '' if it looks right."""
    if element["tag"] != recorded.get("tag"):
        return f"found a <{element['tag']}>, recorded a <{recorded.get('tag')}>"
    if element["name"] != recorded.get("name", ""):
        # Only possible for locators that do not use the name, such as CSS paths, which can match
        # exactly one element and still be the wrong one.
        return f"now named {element['name']!r}, recorded {recorded.get('name', '')!r}"
    now, then = url_shape(element["href"]), url_shape(recorded.get("href", ""))
    if now != then:
        return f"link now goes to {now or 'nowhere'}, recorded {then or 'nowhere'}"
    return ""


def find(session: Session, step: Step) -> tuple[ElementHandle | None, str]:
    """The step's element, or the reason the step is broken."""
    session.settle()
    found = locate(session.page, step.target["locator"])
    try:
        found.first.wait_for(state="visible", timeout=FIND_SECONDS * 1000)
    except TimeoutError:
        return None, "locator matches nothing"
    if (n := found.count()) != 1:
        return None, f"locator matches {n} elements"
    problem = resembles(describe(found), step.target["fingerprint"])
    return (None, problem) if problem else (found.element_handle(), "")


def act(session: Session, step: Step, element: ElementHandle | None) -> None:
    if step.action == "goto":
        session.page.goto(step.value)
    elif step.action == "click":
        # Styled checkboxes are often covered by decoration, so a mouse click would never land.
        if element.evaluate("(e) => e.matches('input[type=checkbox],input[type=radio]')"):
            element.evaluate("(e) => e.click()")
        else:
            element.click()
    elif step.action == "fill":
        element.fill(step.value)
        element.evaluate("(e) => e.blur()")
    elif step.action == "select":
        element.select_option(label=step.value)
    else:
        raise ValueError(f"unknown action {step.action!r}")


def unmet(session: Session, step: Step, requests_before: int, workflow: Workflow, repaired: bool = False,
          came_from: str = "") -> str:
    """What is wrong after a step, or ''. Waits for slow pages, but never for bad requests."""
    deadline = time.monotonic() + EXPECT_SECONDS
    seen: dict[str, None] = {}  # messages such as "Saved" may be gone by the time everything else is there
    while True:
        changes = session.data_changes(requests_before)
        try:
            now = text_lines(session.page)
            seen.update(dict.fromkeys(now))
            problem = step_problem(step, url_shape(session.page.url), now, list(seen), changes, workflow.background,
                                   workflow.inputs, repaired, came_from)
        except Error:  # the page navigated while being read
            problem = "page did not settle"
        if not problem or problem.startswith("data change: sent one") or time.monotonic() > deadline:
            return problem
        session.page.wait_for_timeout(50)


def unseen(session: Session, step: Step) -> list[str]:
    """Recorded texts that do not appear, after giving them time to."""
    deadline, seen = time.monotonic() + EXPECT_SECONDS, ""
    while True:
        with contextlib.suppress(Error):
            seen += "\n".join(text_lines(session.page))
        missing = [t for t in step.expect_text if t not in seen]
        if not missing or time.monotonic() > deadline:
            return missing
        session.page.wait_for_timeout(50)


def run(workflow: Workflow, session: Session, values: dict[str, str] | None = None,
        repairer=None, trying: str | None = None, thorough: bool = False) -> Result:
    """`trying` names a step whose repair is being tried out, which must then show evidence that it worked."""
    started = time.monotonic()
    values = values or {}
    ready = workflow.with_inputs(**values)
    result = Result()

    def stop(step: Step, reason: str) -> Result:
        result.status, result.reason, result.failed_step = "stopped", reason, step.id
        result.seconds = time.monotonic() - started
        return result

    to_save: Workflow | None = None
    came_from = ""
    for i, step in enumerate(ready.steps):
        t = time.monotonic()
        element, skip_checks = None, False
        if step.action != "goto":
            element, broken = find(session, step)
            if broken:
                if repairer is None or result.broke_at:
                    return stop(step, broken)
                result.broke_at, result.broke_because = step.id, broken
                decision = result.decision = repairer.repair(ready, i, session)
                if not decision.accepted:
                    return stop(step, f"repair rejected: {decision.reason}")
                element = decision.element
                to_save = workflow.repaired(i, decision.target, decision.record(), values)
                if not repairer.checks:
                    # Without checks the repair is trusted at once, as record-and-heal tools do.
                    result.saved, to_save, skip_checks = to_save, None, True
        before = len(session.requests)
        try:
            act(session, step, element)
        except Error as e:
            return stop(step, f"could not {step.action}: {e.message.splitlines()[0]}")
        if not skip_checks and (problem := unmet(session, step, before, ready, step.id in (result.broke_at, trying), came_from)):
            return stop(step, problem)
        if thorough and (missing := unseen(session, step)):
            result.unseen[step.id] = missing
        came_from = step.expect_url or came_from
        result.step_seconds[step.id] = round(time.monotonic() - t, 3)
    # A checked repair is saved only once the whole workflow has passed.
    result.saved = to_save or result.saved
    result.seconds = time.monotonic() - started
    return result
