"""Capture each broken page once, so that every system answers from the same evidence.

python -m bench.snapshot [dev]     writes .cache/snapshots/<case>.json and .png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from amber.dom import candidates
from amber.replay import act, find
from bench.__main__ import in_browsers
from bench.cases import Repair, Scene, load
from bench.harness import app_session, workflow

FOLDER = Path(__file__).resolve().parents[1] / ".cache" / "snapshots"


def saved(case: Repair) -> dict:
    return json.loads((FOLDER / f"{case.key}.json").read_text(encoding="utf-8"))


def reach(session, scene: Scene, made) -> tuple[int, str]:
    """Run up to the broken step. Returns its position and why it is broken."""
    for i, step in enumerate(made.steps):
        element = None
        if step.action != "goto":
            if step.id == scene.case.step:
                element, why = find(session, step)
                if element:
                    raise ValueError(f"{scene.case.id}: the step is not broken")
                return i, why
            made = scene.prepared(session, made, i)
            step = made.steps[i]
            element, why = find(session, step)
            if element is None:
                raise ValueError(f"{scene.case.id}: {step.id} broke first: {why}")
        act(session, step, element)
    raise ValueError(f"{scene.case.id}: never reached {scene.case.step}")


def capture(browser, case: Repair) -> str:
    if (FOLDER / f"{case.key}.json").exists():
        return ""
    scene = Scene(case)
    try:
        with app_session(browser, case.app, case.version, scene.script, scene.data) as (_, session):
            made = workflow(case.the_task).with_inputs()
            index, why = reach(session, scene, made)
            session.settle()
            found, handles = candidates(session.page)
            right = scene.right(session, handles)
            if scene.applied and not scene.applied.in_place(session):
                raise ValueError("the change is not in place")
            if bool(right) != case.answer_exists:
                raise ValueError(f"right answers {right}, expected {'some' if case.answer_exists else 'none'}")
            FOLDER.mkdir(parents=True, exist_ok=True)
            session.page.screenshot(path=FOLDER / f"{case.key}.png", full_page=True)
            step = made.steps[index]
            (FOLDER / f"{case.key}.json").write_text(json.dumps({
                "id": case.id, "why": why, "right": right, "candidates": found,
                "step": {"id": step.id, "action": step.action, "value": step.value, "fingerprint": step.target["fingerprint"]},
            }, ensure_ascii=False), encoding="utf-8")
        return ""
    except Exception as e:
        return f"{case.id}: {type(e).__name__}: {str(e)[:200]}"


if __name__ == "__main__":
    cases = load(sys.argv[1] if len(sys.argv) > 1 else "dev")
    problems = [p for p in in_browsers(capture, cases, 3) if p]
    done = sum((FOLDER / f"{c.key}.json").exists() for c in cases)
    print(f"{done} of {len(cases)} pages captured")
    print("\n".join(problems))
