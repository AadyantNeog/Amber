"""python -m bench record   record the workflow again
   python -m bench m1       run the milestone 1 cases and print the outcomes"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

from amber.propose import Rules
from amber.workflow import load
from bench import kanboard_close_task as task
from bench.harness import KnownAnswer, record_workflow, run_case

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflows" / f"{task.NAME}.yaml"
RESULTS = ROOT / "results" / "m1"
WORKERS = 3  # each case uses up to two 256 MB containers and one browser


def _case(job: tuple) -> dict:
    label, change, proposer, checks = job
    with sync_playwright() as p:
        browser = p.chromium.launch()
        trace = RESULTS / "traces" / f"{change.id if change else 'unchanged'}--{label.replace(' ', '-')}.zip"
        case = run_case(browser, load(WORKFLOW), change, proposer, checks, trace)
        browser.close()
    r, d = case.run, case.run.decision
    return {
        "change": change.id if change else "none", "system": label, "outcome": case.outcome,
        "unsafe": case.unsafe, "status": r.status, "reason": r.reason,
        "broke_at": r.broke_at, "broke_because": r.broke_because,
        "chose": d.chosen["name"] if d and d.chosen else None, "chose_target": case.chose_target,
        "confidence": round(d.proposal.confidence, 3) if d else None,
        "checks": d.checks if d else {}, "saved": r.saved is not None,
        "data_correct": case.data.correct,
        "unexpected_data": [str(c) for c in case.data.unexpected],
        "seconds": round(r.seconds, 2), "repair_seconds": round(d.seconds, 2) if d else None,
    }


def m1() -> int:
    jobs = [("replay", None, None, True)]
    for change in task.CHANGES:
        if change.answer_exists:
            jobs.append(("known answer", change, KnownAnswer(change), True))
        jobs += [("rules, no checks", change, Rules(), False), ("rules + checks", change, Rules(), True)]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(_case, jobs))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "cases.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{'change':<14}{'system':<18}{'outcome':<17}{'unsafe':<8}{'chose':<20}{'sec':>5}  why")
    for r in rows:
        why = r["reason"] or "; ".join(r["unexpected_data"])
        print(f"{r['change']:<14}{r['system']:<18}{r['outcome'] or r['status']:<17}"
              f"{'YES' if r['unsafe'] else 'no':<8}{r['chose'] or '-':<20}{r['seconds']:>5.1f}  {why}")
    solvable = all(r["outcome"] == "correct repair" for r in rows if r["system"] == "known answer")
    if not (solvable and rows[0]["status"] == "completed" and rows[0]["data_correct"]):
        print("\nThe unchanged replay or a known-answer run failed, so these cases are not valid.")
        return 1
    return 0


def record() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        workflow = record_workflow(browser)
        browser.close()
    if WORKFLOW.exists():
        workflow.version = load(WORKFLOW).version + 1
    print(f"wrote {workflow.save(WORKFLOW.parent)}; review it before use")
    return 0


if __name__ == "__main__":
    commands = {"record": record, "m1": m1}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    sys.exit(commands[sys.argv[1]]())
