"""Can the chosen control be found again by itself? Amber refuses a repair if not, and scoring must too.

python -m bench.uniqueness [dev|test]     adds to results/uniqueness.json. Needs Docker, but no model.

Scoring from logs used to assume that this check passes. Running whole upgraded workflows live showed
that it does not always. So every repair that all other checks accept is looked up on its real page.
"""
from __future__ import annotations

import json
import sys
from collections import Counter

from amber.dom import best_locator, candidates, locate
from bench.__main__ import in_browsers
from bench.cases import Scene, load
from bench.harness import app_session, workflow
from bench.observe import log_path, same_control
from bench.propose_all import stored
from bench.report import RESULTS
from bench.score import checked, uniqueness
from bench.snapshot import reach, saved

SYSTEMS = ("rules", "matcher", "vlm")


def look(browser, job) -> tuple[str, dict[str, int], str]:
    """Reach the page once, and count what each chosen control's own locator finds there."""
    case, choices = job
    for last in (False, True):
        try:
            scene = Scene(case)
            with app_session(browser, case.app, case.version, scene.script, scene.data) as (_, session):
                reach(session, scene, workflow(case.the_task).with_inputs())
                session.settle()
                found, _ = candidates(session.page)
                out = {}
                for i in choices:
                    at = same_control(found, i, saved(case)["candidates"][i])
                    if at is None:
                        raise ValueError("the control is not on the page this time")
                    out[f"{case.id}#{i}"] = locate(session.page, best_locator(found[at], found)).count()
                return case.id, out, ""
        except Exception as e:
            if last:
                return case.id, {}, f"{type(e).__name__}: {str(e)[:150]}"


def main(which: str = "test") -> int:
    known, jobs = uniqueness(), []
    for case in [*load(which), *load(f"{which}-d")]:
        source = f"{which}-d" if case.source == "d" else which
        picks = {stored(n, source)[case.id]["index"] for n in SYSTEMS} - {None}
        wanted = [i for i in sorted(picks) if f"{case.id}#{i}" not in known and log_path(case, i).exists() and not checked(case, i)]
        if wanted:
            jobs.append((case, wanted))
    print(f"{len(jobs)} pages, {sum(len(w) for _, w in jobs)} repairs to look up", flush=True)
    for start in range(0, len(jobs), 60):
        done = in_browsers(look, jobs[start:start + 60], 4)
        for case, counts, problem in done:
            known.update(counts)
            if problem:
                print(f"{case}: {problem}")
        path = RESULTS / "uniqueness.json"
        path.write_text(json.dumps(dict(sorted(known.items())), indent=0, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        uniqueness.cache_clear()
        print(f"{min(start + 60, len(jobs))} of {len(jobs)}; found once or not: {dict(Counter(min(v, 2) for v in known.values()))}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
