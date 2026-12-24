"""python -m bench.observe_all [dev]     run every distinct answer that any proposer gave"""
from __future__ import annotations

import json
import sys

from bench.__main__ import in_browsers
from bench.cases import load
from bench.observe import log_path, observe
from bench.propose_all import ANSWERS, stored
from bench.snapshot import saved


WORKERS = 3  # a model, Stagehand and more browsers than this do not fit in 16 GB


def read(job) -> dict:
    return json.loads(log_path(job[0], job[1]).read_text(encoding="utf-8"))


def attempt(browser, job):
    for last in (False, True):
        try:
            observe(browser, job)
            return ""
        except Exception as e:
            if last:
                return f"{job[0].id} choice {job[1]}: {type(e).__name__}: {str(e)[:160]}"


def main(which: str = "dev") -> int:
    names = [p.stem.removesuffix(f"-{which}") for p in sorted(ANSWERS.glob(f"*-{which}.json"))]
    jobs = {}
    for case in load(which):
        found = saved(case)["candidates"]
        for name in names:
            i = stored(name, which).get(case.id, {}).get("index")
            if i is not None and not log_path(case, i).exists():
                jobs[(case.id, i)] = (case, i, found[i])
    problems = [p for p in in_browsers(attempt, list(jobs.values()), WORKERS) if p]
    # A click that timed out may only mean a busy machine. It has to fail again, on a quiet one.
    again = [j for j in jobs.values() if log_path(j[0], j[1]).exists() and "could not" in read(j)["end"]]
    for j in again:
        log_path(j[0], j[1]).unlink()
    problems += [p for p in in_browsers(attempt, again, 1) if p]
    print(f"{len(again)} failed actions tried again, {sum('could not' in read(j)['end'] for j in again if log_path(j[0], j[1]).exists())} failed twice")
    print(f"{len(jobs) - len(problems)} of {len(jobs)} new answers run, from {', '.join(names)}")
    print("\n".join(problems))
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
