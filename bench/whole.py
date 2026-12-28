"""How many workflows does Amber finish on a newer version of the app, with no help at all?

python -m bench.whole [dev|test]     writes results/whole-<which>.json. Needs Docker and Ollama.

Set B tests one repair at a time, with the other broken steps already mended. Here nothing is mended.
The spec promised this number and the first report left it out. Amber repairs one step per run, so a
workflow that broke in two places cannot be finished.
"""
from __future__ import annotations

import json
import sys

from amber.match import CUTOFF, Matcher, MatcherThenVlm
from amber.vlm import OllamaVlm
from bench.__main__ import in_browsers
from bench.apps.catalog import APPS
from bench.cases import DEV, load
from bench.harness import run_task
from bench.report import RESULTS
from bench.tasks import TASKS


def once(browser, job) -> dict:
    name, version, mode, breaks = job
    out = {"workflow": name, "version": version, "mode": mode, "broken_steps": breaks}
    proposer = None if mode == "replay only" else MatcherThenVlm(Matcher(), OllamaVlm(), CUTOFF)
    try:
        done = run_task(browser, TASKS[name], version=version, proposer=proposer, checks=mode == "with checks")
    except Exception as e:
        return {**out, "finished": False, "why": f"{type(e).__name__}: {str(e)[:200]}", "error": True}
    changed = [str(c)[:200] for c in done.data.unexpected]
    return {**out, "finished": done.run.status == "completed" and done.data.correct, "repaired": done.run.saved is not None,
            "stopped_at": done.run.failed_step, "why": done.run.reason[:200], "wrong_changes": changed}


def main(which: str = "test") -> int:
    broken: dict = {}
    for c in load(which):
        if c.source == "b":
            broken[(c.task, c.version)] = broken.get((c.task, c.version), 0) + 1
    pairs = [(t.name, v, broken.get((t.name, v), 0)) for t in TASKS.values() if (t.app in DEV) == (which == "dev") for v in APPS[t.app].chosen]
    jobs = [(n, v, m, b) for m in ("replay only", "without checks", "with checks") for n, v, b in pairs]
    rows = in_browsers(once, jobs, 3)
    failed = [r for r in rows if "error" in r]
    if len(failed) > len(rows) / 10:
        raise SystemExit(f"{len(failed)} of {len(rows)} runs could not start, so nothing was saved: {failed[0]['why']}")
    (RESULTS / f"whole-{which}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for mode in ("replay only", "without checks", "with checks"):
        some = [r for r in rows if r["mode"] == mode]
        for label, part in (("unbroken", [r for r in some if not r["broken_steps"]]), ("broken in one place", [r for r in some if r["broken_steps"] == 1]),
                            ("broken in several", [r for r in some if r["broken_steps"] > 1])):
            print(f"{mode:<15} {label:<20} finished {sum(r['finished'] for r in part)} of {len(part)}, "
                  f"wrong changes in {sum(bool(r.get('wrong_changes')) for r in part)}, errors {sum('error' in r for r in part)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
