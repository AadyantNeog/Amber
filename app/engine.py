"""Run a taught task with no AI, repair what broke, and say plainly how sure the result is.

ok        everything went as taught
repaired  something had changed, the repair is well supported, and it was saved
check     it finished, but a person should look before the result or the repair is trusted
failed    it could not finish
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from playwright.sync_api import Browser, ElementHandle, Error, TimeoutError

from amber.check import RISKY_WORDS, evidence
from amber.dom import candidates, describe, locate, locators, text_lines, url_shape
from amber.match import CUTOFF, Matcher
from amber.workflow import Step, fingerprint

from . import collect
from .browser import Visit, loose, same_site, visit
from .rules import Rules, read as read_rules
from .task import Patch, Task

FIND_SECONDS = 8.0
LIST_SECONDS = 12.0
MORE_SECONDS = 8.0
_NEXT = re.compile(r"^(next( page)?|older( posts)?|(load|show|view) more.*|more results|[›»→>])$", re.I)
UNLIKELY = 0.5  # below this the best match is more likely wrong than right, so Amber stops


@dataclass
class Report:
    task: str
    status: str = "ok"
    note: str = ""
    items: list[dict] = field(default_factory=list)
    patches: list[Patch] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)
    pictures: list[str] = field(default_factory=list)
    worth_retrying: bool = False  # it may only have been slow
    blocked: int = 0  # requests stopped because they could have changed something
    address: str = ""
    seconds: float = 0.0


@lru_cache(maxsize=1)
def matcher() -> Matcher:
    return Matcher()


def plain(name: str) -> str:
    """A name with its numbers left open: "Contract (1)" is the same control as "Contract (2)"."""
    return re.sub(r"\d[\d,.]*", "#", name).strip().lower()


def label(step: Step) -> str:
    name = step.target["fingerprint"].get("name", "") if step.target else ""
    what = {"click": "click", "fill": "type in", "search": "search in", "select": "choose in", "goto": "open"}[step.action]
    return f"{what} “{name[:50]}”" if name else f"{what} {step.value or 'a control with no name'}"


def after(step: Step) -> str:
    """ "after clicking “Next”", for sentences about what followed a step."""
    first, _, rest = label(step).partition(" ")
    return f"after {({'click': 'clicking', 'type': 'typing', 'search': 'searching', 'choose': 'choosing', 'open': 'opening'})[first]} {rest}"


def _is(now: dict, was: dict) -> bool:
    return (now["role"] == was.get("role", "") and plain(now["name"]) == plain(was.get("name", ""))
            and (not was.get("href") or loose(now["href"]) == loose(was["href"])))


def find(v: Visit, step: Step) -> ElementHandle | None:
    """The step's control: by its saved locator, or by its name if only numbers in it changed."""
    was = step.target["fingerprint"]
    hits = locate(v.page, step.target["locator"])
    end = time.monotonic() + FIND_SECONDS
    while time.monotonic() < end:
        try:
            handles = hits.element_handles()
            if right := [h for h in handles if _is(describe(h), was)]:
                if len(right) == 1 or was.get("href"):  # several links to one place are as good as one
                    return right[0]
            elif was.get("name"):
                found, all_handles = candidates(v.page)
                right = [h for c, h in zip(found, all_handles) if _is(c, was)]
                if len(right) == 1:
                    return right[0]
        except Error:
            pass  # the page was being redrawn
        v.page.wait_for_timeout(250)
    return None


@dataclass
class Fix:
    element: ElementHandle | None = None
    patch: Patch | None = None
    reason: str = ""
    doubt: str = ""


def propose(v: Visit, step: Step, inputs: dict[str, str]) -> Fix:
    """The control most likely to be the lost one. Nothing it does can reach the site as a change."""
    was = step.target["fingerprint"]
    found, handles = candidates(v.page)
    answer = matcher().propose(step, found)
    if answer.index is None or answer.confidence < UNLIKELY:
        return Fix(reason="nothing on the page is close enough")
    now = found[answer.index]
    old = f"“{was['name'][:60]}”" if was.get("name") else "a control with no name"
    called = f"“{now['name'][:60]}”" if now["name"] else "a control with no name"
    if now["disabled"] or (step.action in ("fill", "search") and not now["editable"]) or (step.action == "select" and now["tag"] != "select"):
        return Fix(reason=f"the closest match, {called}, cannot be used that way")
    if now["href"] and not now["href"].startswith("#") and not same_site(v.site, v.page.url, now["href"]):
        return Fix(reason=f"the closest match, {called}, leads to another site")
    for value in filter(None, inputs.values()):
        if value.lower() in was.get("name", "").lower() and value.lower() not in now["name"].lower():
            return Fix(reason=f"the closest match, {called}, does not mention “{value}”")
    # Tried in order until one finds this control and nothing else, so the repair can be used again.
    locator = next((l for l in locators(now, found) if locate(v.page, l).count() == 1), None)
    if locator is None:
        return Fix(reason=f"the closest match, {called}, cannot be told apart from others")
    says = f"{old} is now {called} ({answer.confidence:.0%} sure)"
    risky = {w.lower() for w in RISKY_WORDS.findall(now["name"])} - {w.lower() for w in RISKY_WORDS.findall(was.get("name", ""))}
    doubt = f"{says}, which sounds riskier" if risky else says if answer.confidence < CUTOFF else ""
    return Fix(handles[answer.index], Patch(says, step.id, "target", {"locator": locator, "fingerprint": fingerprint(now)}), doubt=doubt)


def act(v: Visit, step: Step, element: ElementHandle | None) -> None:
    if step.action == "goto":
        v.goto(step.value)
    elif step.action == "click":
        if element.evaluate("(e) => e.matches('input[type=checkbox],input[type=radio]')"):
            element.evaluate("(e) => e.click()")
        else:
            element.click()
    elif step.action in ("fill", "search"):
        element.fill(step.value)
        element.press("Enter") if step.action == "search" else element.evaluate("(e) => e.blur()")
    elif step.action == "select":
        options = element.evaluate("(e) => [...e.options].map((o) => o.label)")
        same = [o for o in options if o == step.value] or [o for o in options if plain(o) == plain(step.value)]
        if len(same) != 1:
            raise ValueError(f"there is no choice called “{step.value}” any more")
        element.select_option(label=same[0])
    else:
        raise ValueError(f"unknown action {step.action!r}")


def run(browser: Browser, task: Task, values: dict[str, str] | None = None, pictures: Path | None = None,
        rules: Rules | None = None, script: str | None = None) -> Report:
    started, values = time.monotonic(), values or {}
    ready = task.workflow.with_inputs(**values)
    out = Report(task.name, values=dict(ready.inputs))
    rules = rules or read_rules(task.site)
    with visit(browser, task.site, rules, script) as v:
        def snap(name: str) -> None:
            if pictures:
                pictures.mkdir(parents=True, exist_ok=True)
                path = pictures / f"{len(out.pictures) + 1}-{name}.jpg"
                v.page.screenshot(path=path, type="jpeg", quality=60)
                out.pictures.append(path.name)

        try:
            out.note = _steps(v, ready, out, snap)
            if not out.note:
                _collect(v, task, out)
                snap("result")
        except (Error, ValueError) as e:
            out.worth_retrying = isinstance(e, TimeoutError) and not v.refused
            out.note = v.refused or (f"the site took too long: {str(e).splitlines()[0]}" if isinstance(e, TimeoutError) else str(e).splitlines()[0])
        out.blocked, out.address = len(v.blocked), v.page.url
        if out.note:
            out.status, out.items = "failed", []
            try:
                snap("stopped")
            except Error:
                pass
        elif out.doubts:
            out.status, out.note = "check", "; ".join(out.doubts)
        elif out.patches:
            out.status, out.note = "repaired", "; ".join(p.says for p in out.patches)
    out.seconds = round(time.monotonic() - started, 1)
    return out


def run_patiently(*args, **more) -> Report:
    """One more try if the first may only have been slow, before bothering a person."""
    first = run(*args, **more)
    return run(*args, **more) if first.worth_retrying else first


def _steps(v: Visit, ready, out: Report, snap) -> str:
    """Do every step. Returns why it had to stop, or ''."""
    before, unproven = "", None  # `unproven`: a repair that nothing has supported yet
    for step in ready.steps:
        element, fixed = None, None
        if step.action != "goto":
            element = find(v, step)
            if element is None:
                snap("broken")
                fixed = propose(v, step, ready.inputs)
                if fixed.element is None:
                    return f"could not {label(step)}: {fixed.reason}"
                out.patches.append(fixed.patch)
                if fixed.doubt:
                    out.doubts.append(fixed.doubt)
                element = fixed.element
            elif unproven:
                unproven = None  # the next control was where it should be, so the repair did its job
        moves = bool(step.expect_url) and loose(step.expect_url) != loose(before or "/")
        if moves and step.action != "goto":
            v.wait_turn()
        act(v, step, element)
        there = v.arrive(step.expect_url)
        if why := v.problem():
            return f"stopped after trying to {label(step)}: {why}"
        if not there:
            now = url_shape(v.page.url)
            out.doubts.append(f"{after(step)}, the address is {now}, not {step.expect_url} as before")
            out.patches.append(Patch(f"{after(step)}, the address is {now}", step.id, "expect_url", now))
        elif not moves and step.expect_text:
            got, of = evidence(step, url_shape(v.page.url), text_lines(v.page), ready.inputs, step.expect_url or "")
            if of and not got:
                out.doubts.append(f"{after(step)}, none of the usual text is there")
                out.patches.append(Patch(f"{after(step)}, the usual text is gone", step.id, "expect_text", []))
        if moves and there:
            unproven = None  # reaching the recorded address supports every repair on the way to it
        elif fixed:
            unproven = fixed
        before = step.expect_url or before
        snap(step.action)
    if unproven and not out.doubts:
        out.doubts.append(f"{unproven.patch.says}, and nothing on the page confirms it")
    return ""


def _collect(v: Visit, task: Task, out: Report) -> None:
    end = time.monotonic() + LIST_SECONDS
    while True:  # an empty list may only mean that the page is still loading
        try:
            items, now = collect.read(v.page, task.collect.item)
        except Error:
            items, now = [], None  # it was being replaced
        if items or time.monotonic() > end:
            break
        v.page.wait_for_timeout(300)
    if items:  # a list is often filled in pieces
        v.settle()
        items, now = collect.read(v.page, task.collect.item)
    links = task.collect.links
    for name, value in out.values.items():
        links = links.replace(f"${{{name}}}", value)
    out.worth_retrying = not items
    if why := collect.doubt(replace(task.collect, links=links), items, bool(now)):
        out.doubts.append(why)
        if now:
            out.patches.append(Patch("the list has a new look", field="item", value=now))
        if items and (shape := collect.link_shape(items)) != links:
            out.patches.append(Patch(f"items now link to {shape}", field="links", value=shape))
    out.items = items if out.doubts or task.collect.pages < 2 else _more_pages(v, task, items)


def _next(v: Visit) -> ElementHandle | None:
    """The control that leads to more results. The last one, because it sits below the list."""
    found, handles = candidates(v.page)
    hits = [h for c, h in zip(found, handles) if _NEXT.match(c["name"].strip()) and not c["disabled"]
            and (not c["href"] or c["href"].startswith("#") or same_site(v.site, v.page.url, c["href"]))]
    return hits[-1] if hits else None


def _more_pages(v: Visit, task: Task, items: list[dict]) -> list[dict]:
    """Turn the page, or scroll where a list grows by itself, until there is nothing new or enough was read."""
    key = lambda i: (i["link"], i["title"])
    known = {key(i): i for i in items}
    for _ in range(task.collect.pages - 1):
        before = len(known)
        try:
            if control := _next(v):
                v.wait_turn()
                control.click()
            else:
                v.page.mouse.wheel(0, 100_000)
            end = time.monotonic() + MORE_SECONDS
            while len(known) == before and time.monotonic() < end:
                v.page.wait_for_timeout(300)
                try:
                    more, _now = collect.read(v.page, task.collect.item)
                except Error:
                    continue  # the page is being replaced
                known.update({key(i): i for i in more if key(i) not in known})
            v.settle()
            if v.problem():
                break
            known.update({key(i): i for i in collect.read(v.page, task.collect.item)[0] if key(i) not in known})
        except Error:
            break  # what was read so far is still right
        if len(known) == before:
            break
    return list(known.values())
