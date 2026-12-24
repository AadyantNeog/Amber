"""Run a case with a given answer, stopping for nothing, and log what happened at every step.

One run tells us both results. Without checks an answer is simply trusted, so the end of this run is
the outcome. With checks, the first check that this log would have failed decides. That is only valid
because a checked repair is tried on a copy first: a rejected one never touches the real data.
`python -m bench.agree` tests that against the real pipeline.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from playwright.sync_api import Error

from amber.dom import candidates, text_lines, url_shape
from amber.replay import act, find
from bench.cases import Repair, Scene
from bench.harness import app_session, judge_data, workflow

LOGS = Path(__file__).resolve().parents[1] / ".cache" / "logs"


def lines_over_time(session, seconds: float = 1.2) -> tuple[list[str], list[str]]:
    """Text on the page now, and text seen at any moment: messages like "Saved" soon disappear."""
    seen: dict[str, None] = {}
    end = time.monotonic() + seconds
    now: list[str] = []
    while time.monotonic() < end:
        try:
            now = text_lines(session.page)
            seen.update(dict.fromkeys(now))
        except Error:
            pass  # navigating
        session.page.wait_for_timeout(120)
    session.settle()
    now = text_lines(session.page)
    seen.update(dict.fromkeys(now))
    return now, list(seen)


def same_control(found: list[dict], index: int, wanted: dict) -> int | None:
    """Where a captured control is in a list read later. Lists can shift when a page draws in another
    order, so it is matched by what it is, and by position only to choose between equals."""
    keys = ("role", "name", "href", "css"), ("role", "name", "href"), ("role", "name")
    for key in keys:
        same = [i for i, c in enumerate(found) if all(c[k] == wanted[k] for k in key)]
        if same:
            return min(same, key=lambda i: abs(i - index))
    return None


def log_path(case: Repair, choice: int) -> Path:
    return LOGS / f"{case.key}--{choice}.json"


def observe(browser, job: tuple[Repair, int, dict | None]) -> dict:
    """`choice` is a position in the captured candidate list; `expected` guards against a list that moved."""
    case, choice, expected = job
    path = log_path(case, choice)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    scene = Scene(case)
    out = {"id": case.id, "choice": choice, "steps": [], "end": "completed", "chose_right": None}
    with app_session(browser, case.app, case.version, scene.script, scene.data) as (inst, session):
        made = workflow(case.the_task).with_inputs()
        for i, step in enumerate(made.steps):
            element = None
            if step.action != "goto":
                if step.id == case.step:
                    session.settle()
                    found, handles = candidates(session.page)
                    at = same_control(found, choice, expected) if expected else choice
                    if at is None:
                        raise ValueError(f"{case.id}: {expected['name']!r} is not on the page this time")
                    element, out["chose_right"] = handles[at], at in scene.right(session, handles)
                else:
                    made = scene.prepared(session, made, i)
                    step = made.steps[i]
                    element, why = find(session, step)
                    if element is None:
                        out["end"] = f"{step.id}: {why}"
                        break
            sent, before = len(session.requests), text_lines(session.page) if i else []
            try:
                act(session, step, element)
            except Error as e:
                out["end"] = f"{step.id}: could not {step.action}: {e.message.splitlines()[0]}"
                break
            now, seen = lines_over_time(session)
            out["steps"].append({
                "id": step.id, "url": url_shape(session.page.url), "before": before, "after": now, "seen": seen,
                "data_changes": session.data_changes(sent),
                "requests": sorted({f"{r['method']} {url_shape(r['url'])}" for r in session.requests[sent:]
                                    if r["kind"] in ("document", "xhr", "fetch")})})
        session.settle()
        verdict = judge_data(inst, session, case.the_task, case.version, scene.data)
    out["data_correct"] = verdict.correct
    out["unexpected"] = [str(c)[:300] for c in verdict.unexpected]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
