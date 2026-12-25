"""python -m bench record [task ...]        record workflows again
   python -m bench replay TIMES [task ...]   replay on unchanged apps and judge every run
   python -m bench reproduce                rebuild every results table from stored records"""
from __future__ import annotations

import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import sync_playwright

from bench.harness import WORKFLOWS, record, run_task
from bench.tasks import TASKS, Task

WORKERS = 4


def in_browsers(work, jobs: list, workers: int = WORKERS) -> list:
    """Run work(browser, job) for every job, several at a time, each with its own browser."""
    def one(job):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                return work(browser, job)
            finally:
                browser.close()

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, jobs))


def _record(browser, task: Task) -> tuple[bool, str]:
    try:
        made, verdict, moved = record(browser, task)
    except Exception as e:
        return False, f"FAILED {task.name}: {type(e).__name__}: {str(e)[:500]}"
    if not verdict.correct:
        return False, (f"WRONG  {task.name}: unexpected {[str(c) for c in verdict.unexpected]} "
                       f"missing {[f'{m.kind} {m.table} {m.where}' for m in verdict.missing]}")
    path = WORKFLOWS / f"{task.name}.yaml"
    if path.exists():
        from amber.workflow import load
        made.version = load(path).version + 1
    made.save(WORKFLOWS)
    risks = Counter(s.risk for s in made.steps)
    return True, f"ok     {task.name}: {len(made.steps)} steps {dict(risks)}" + (f", fallback locator on {moved}" if moved else "")


def _replay(browser, task: Task) -> tuple[str, str, float]:
    try:
        out = run_task(browser, task)
    except Exception as e:
        return task.name, f"{type(e).__name__}: {str(e)[:200]}", 0
    good = out.run.status == "completed" and out.data.correct
    why = "ok" if good else (f"{out.run.failed_step}: {out.run.reason}" if out.run.reason else
                             f"data: {[str(c) for c in out.data.unexpected]} missing {len(out.data.missing)}")
    return task.name, why, out.run.seconds


def main(command: str, *args: str) -> int:
    if command == "reproduce":
        from bench.reproduce import main as reproduce
        return reproduce()
    if command == "record":
        rows = in_browsers(_record, [TASKS[n] for n in args or TASKS])
        print("\n".join(text for _, text in rows))
        return not all(ok for ok, _ in rows)
    times, names = int(args[0]), args[1:] or tuple(TASKS)
    rows = in_browsers(_replay, [TASKS[n] for _ in range(times) for n in names])
    for name in names:
        mine = [r for r in rows if r[0] == name]
        good = sorted(s for _, why, s in mine if why == "ok")
        print(f"{name:<26}{len(good):>3} of {len(mine)}  median {good[len(good) // 2] if good else 0:.1f}s  "
              + "; ".join(f"{n}x {w}" for w, n in Counter(w for _, w, _ in mine if w != "ok").items()))
    return not all(why == "ok" for _, why, _ in rows)


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("record", "replay", "reproduce"):
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
