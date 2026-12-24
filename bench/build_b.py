"""Set B: the steps that real upgrades break, one case each.

python -m bench.build_b look [task ...]   list broken steps that have no label yet, with the page's controls
python -m bench.build_b                   check every label by finishing the workflow with it, and save

Each workflow is walked to its end. Where a step is broken the labelled answer is used, so that later
steps are reached too. Expected results are not enforced here, only noted: this is about locators.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter

from playwright.sync_api import Error

from amber.dom import candidates, describe, locate
from amber.replay import act, find, unmet
from bench.__main__ import in_browsers
from bench.apps.catalog import APPS
from bench.build_a import SETS
from bench.harness import app_session, judge_data, workflow
from bench.labels_b import ANSWERS
from bench.tasks import TASKS


def answer_for(task: str, step: str, version: str):
    known = ANSWERS.get((task, step), {})
    return known.get(version, known.get("*"))


def is_break(why: str) -> bool:
    """A changed link or tag on an otherwise matching element may be a false alarm; the label says."""
    return why.startswith(("locator matches", "now named"))


def walk(browser, job) -> dict:
    name, version = job
    task, made = TASKS[name], workflow(TASKS[name])
    out = {"task": name, "version": version, "cases": [], "notes": [], "end": "completed"}
    with app_session(browser, task.app, version) as (inst, session):
        for step in made.with_inputs().steps:
            element = None
            if step.action != "goto":
                element, why = find(session, step)
                if element is None:
                    controls = candidates(session.page)[0]
                    answer = answer_for(name, step.id, version)
                    case = {"id": f"{name}/{step.id}/{version}", "app": task.app, "task": name, "step": step.id,
                            "version": version, "why": why, "answers": answer, "false_alarm": False,
                            "candidates": len(controls)}
                    out["cases"].append(case)
                    if answer is None:
                        case["controls"] = [f"{c['role']}:{c['name'][:40]}" + ("" if c["name"] else f"[{c['css'][-60:]}]")
                                            + (f" ->{c['href'][:40]}" if c["href"] else "") for c in controls]
                        out["end"] = f"no label for {step.id}"
                        break
                    if not answer:
                        out["end"] = f"no right answer at {step.id}"
                        break
                    hit = locate(session.page, answer[0])
                    if not hit.count():
                        out["end"] = f"label for {step.id} finds nothing"
                        break
                    element = hit.first.element_handle()
                    # Did the saved locator already find this very element? Then nothing was broken.
                    old = locate(session.page, step.target["locator"])
                    if old.count() == 1:
                        case["false_alarm"] = bool(old.evaluate("(a, b) => a === b || (!!a.href && a.href === b.href)", element))
                    case["now"] = {k: describe(element)[k] for k in ("tag", "role", "name", "href")}
            sent = len(session.requests)
            try:
                act(session, step, element)
            except Error as e:
                out["end"] = f"could not {step.action} {step.id}: {e.message.splitlines()[0]}"
                break
            session.settle()
            if step.action != "goto" and (problem := unmet(session, step, sent, made.with_inputs())):
                out["notes"].append(f"{step.id}: {problem}")
        session.settle()
        verdict = judge_data(inst, session, task, version)
        out["data_correct"] = verdict.correct
        out["data"] = [str(c)[:300] for c in verdict.unexpected] + [f"missing {m.kind} {m.table}" for m in verdict.missing]
    return out


def main(*args: str) -> int:
    look = args[:1] == ("look",)
    names = args[1:] if look and len(args) > 1 else [n for n in TASKS]
    jobs = [(n, v) for n in names for v in APPS[TASKS[n].app].chosen]
    walks = in_browsers(walk, jobs, 3)
    if look:
        for w in walks:
            print(f"\n{w['task']} {w['version']}: {w['end']}, data {'ok' if w['data_correct'] else w['data']}")
            for c in w["cases"]:
                print(f"  {c['step']}: {c['why']}" + (f"  = {c.get('now')}" if c["answers"] else ""))
                if "controls" in c:
                    print("     " + " | ".join(c["controls"])[:3500])
        return 0
    cases = [c for w in walks for c in w["cases"]]
    solved = all(w["data_correct"] and w["end"] == "completed" or w["end"].startswith("no right answer") for w in walks)
    breaks = [c for c in cases if not c["false_alarm"]]
    test = [c for c in breaks if APPS[c["app"]].name in ("vikunja", "mealie")]
    (SETS / "b.json").write_text(json.dumps({
        "confirmed_by": None, "cases": cases,
        "checks_that_failed_on_correct_steps": {f"{w['task']}/{w['version']}": w["notes"] for w in walks if w["notes"]},
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"set B: {len(breaks)} breaks ({len(test)} on test apps, from "
          f"{len({(c['task'], c['step']) for c in test})} distinct steps), {len(cases) - len(breaks)} false alarms, "
          f"{sum(not c['answers'] for c in breaks)} with no right answer")
    print("  by app:", dict(Counter(c["app"] for c in breaks)))
    noted = sum(len(w["notes"]) for w in walks)
    print(f"  expected results failed on {noted} correctly done steps, in {sum(bool(w['notes']) for w in walks)} of {len(walks)} walks")
    for w in walks:
        if not (w["data_correct"] and w["end"] == "completed"):
            print("  UNFINISHED", w["task"], w["version"], w["end"])
    return not solved


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
