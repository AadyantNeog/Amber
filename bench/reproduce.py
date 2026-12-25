"""Rebuild every results table from the stored records and compare each with the published one.

python -m bench reproduce     or, with only Docker: docker compose run --rm amber reproduce

Needs no browser, app, model or network. Tables are written to a temporary folder, never over the
published ones. The rules and the matcher are asked again from scratch. The VLM and Stagehand are not:
their stored answers are used, and so are the logs of what each answer did in the real apps.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bench.records import unpack

RESULTS = Path(__file__).resolve().parents[1] / "results"
SHOWN = ("final test, as frozen", "final test, one answer key corrected", "final test, single controls")


def published(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def same(built, name: str) -> str:
    return "" if json.loads(json.dumps(built)) == published(name) else f"differs from results/{name}"


def table(which: str, against: str, out: Path) -> str:
    from bench import report
    report.RESULTS = out
    report.main(which)
    return same(json.loads((out / f"table-{which}.json").read_text(encoding="utf-8")), against)


def controls(which: str, out: Path) -> str:
    from bench import element_test
    element_test.RESULTS = out
    element_test.main(which)
    name = f"elements-{which}.json"
    return same(json.loads((out / name).read_text(encoding="utf-8")), name)


def locators(out: Path) -> str:
    from bench.drift_summary import summarise
    return same(summarise(), "m1b/summary.json")


def checks_on_development_apps(out: Path) -> str:
    """The README's claim that the checks accept all 46 right repairs on real upgrades and no wrong one."""
    from bench import tune_checks
    seen = io.StringIO()
    with contextlib.redirect_stdout(seen):
        tune_checks.main()
    first = seen.getvalue().splitlines()[0]
    print(first)
    return "" if first.startswith("real upgrades: accepts 46 of 46 good repairs, 0 of 177 bad ones") else f"now says: {first}"


def ask_again(name: str, out: Path) -> str:
    """Put every stored page to a proposer that needs no model server, and compare its answers."""
    from amber.match import Matcher
    from amber.propose import Rules
    from bench import element_test
    from bench.cases import load
    from bench.propose_all import as_step, stored
    from bench.snapshot import saved
    proposer = Matcher() if name == "matcher" else Rules(cutoff=0.0)
    asked, changed = 0, []
    for which in ("dev", "dev-d", "test", "test-d", "dev-c", "test-c"):
        if which.endswith("-c"):
            pages = [(c["id"], element_test.step_of(c), c["found"]) for c in element_test.cases(which[:-2])]
        else:
            pages = [(c.id, as_step(snap), snap["candidates"]) for c in load(which) for snap in [saved(c)]]
        before = stored(name, which)
        for case, step, found in pages:
            now, then = proposer.propose(step, found, None), before[case]
            asked += 1
            if now.index != then["index"] or abs(now.confidence - then["confidence"]) > 0.001:
                changed.append(case)
    print(f"{name}: asked {asked} times, {len(changed)} answers changed")
    return f"{len(changed)} answers changed, such as {changed[0]}" if changed else ""


PARTS = {
    "final test, as frozen": (table, "test", "table-test-as-frozen.json"),
    "final test, one answer key corrected": (table, "test", "table-test.json"),
    "final test, single controls": (controls, "test"),
    "development apps": (table, "dev", "table-dev.json"),
    "development apps, single controls": (controls, "dev"),
    "development apps, how the checks judge repairs": (checks_on_development_apps,),
    "how often real upgrades break locators": (locators,),
    "asking the rules again": (ask_again, "rules"),
    "asking the matcher again": (ask_again, "matcher"),
}


def rebuild(title: str, records: str) -> tuple[str, str, str]:
    """One part, in a process of its own, reading the unpacked records in place of .cache."""
    from bench import element_dev, observe, snapshot, tune_checks
    folder = Path(records)
    # As frozen, one workflow had been judged with a wrong answer key; those logs are kept apart.
    observe.LOGS = folder / ("logs-with-frozen-key" if title == "final test, as frozen" else "logs")
    snapshot.FOLDER = tune_checks.FOLDER = folder / "snapshots"
    element_dev.WORK = folder / "set-c"
    work, *args = PARTS[title]
    text = io.StringIO()
    with tempfile.TemporaryDirectory() as out, contextlib.redirect_stdout(text):
        try:
            problem = work(*args, Path(out))
        except Exception as e:
            problem = f"{type(e).__name__}: {str(e)[:300]}"
    return title, problem, text.getvalue()


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        records = Path(folder)
        for kind in ("snapshots", "set-c", "logs"):
            unpack(kind, records / kind)
        for kind in ("logs", "logs-as-frozen"):  # the second replaces some of the first
            unpack(kind, records / "logs-with-frozen-key")
        # A new process for each part, because each reads its records from its own place.
        with ProcessPoolExecutor(4, max_tasks_per_child=1) as pool:
            done = list(pool.map(rebuild, PARTS, [folder] * len(PARTS)))
    for title, _, text in done:
        if title in SHOWN:
            print(f"\n######## {title}\n{text.strip()}")
    print("\n######## Compared with the published results")
    for title, problem, _ in done:
        print(f"{'DIFFERENT' if problem else 'same':<10}{title}{': ' + problem if problem else ''}")
    bad = sum(bool(p) for _, p, _ in done)
    print(f"\n{len(done) - bad} of {len(done)} parts match, in {time.monotonic() - started:.0f} seconds.")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
