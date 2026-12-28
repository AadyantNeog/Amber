"""Amber, for tasks that read a website and collect a list.

python -m app open                     open Amber in your browser (or double-click Amber.cmd)

Everything can also be done from here:
python -m app                          list the tasks and how their last run went
python -m app teach NAME ADDRESS       show Amber a new task in a browser window
python -m app run [NAME ...]           run some tasks, or all of them, and list what is new
python -m app run NAME search=robots   run once with another value
python -m app also NAME company=notion run it with this value too, every time
python -m app keep NAME robotics,rl    show only items with one of these words (nothing after NAME shows all)
python -m app show NAME                the last run in detail
python -m app approve NAME             accept the last run's results and changes
python -m app undo NAME                go back to the version before the last change
"""
from __future__ import annotations

import sys

from playwright.sync_api import Error, sync_playwright

from . import work
from .store import Store
from .task import add_also, everything, options, undo
from .teach import Stopped, Terminal, lesson

SAYS = {"ok": "ok", "repaired": "ok, after a repair", "check": "PLEASE CHECK", "failed": "FAILED"}


def run_tasks(names: list[str], values: dict[str, str]) -> int:
    known = everything()
    if missing := [n for n in names if n not in known]:
        raise SystemExit(f"no task called {', '.join(missing)}. Known: {', '.join(known)}")
    wanted = [work.Job(known[names[0]], values)] if values else work.jobs(names)
    done = work.run_jobs(wanted)
    for d in done:
        r = d.report
        found = f", {len(r.items)} found, {len(d.new)} new" if r.status != "failed" else ""
        print(f"\n{d.job.title}: {SAYS[r.status]}{found} ({r.seconds:.0f} s)")
        if r.note:
            print(f"  {r.note}")
        if r.status == "check":
            for p in r.patches:
                print(f"  would save: {p.says}")
            print(f"  See my/pictures/{d.pictures}. If it is right: python -m app approve {d.job.name}")
        for i in d.new[:5]:
            print(f"  - {i['title'][:100]}\n    {i['link']}")
        if len(d.new) > 5:
            print(f"  ... and {len(d.new) - 5} more")
    print("\nFull lists are in my/results. To read them comfortably: python -m app open")
    return any(d.report.status == "failed" for d in done)


def show(name: str) -> int:
    last = Store().last(name)
    if not last:
        raise SystemExit(f"{name} has not been run yet")
    print(f"{name}, {last['at']}: {SAYS[last['status']]} {last['answer']}\n  {last['note']}\n  ended at {last['address']}")
    print(f"  {last['blocked']} requests that could have changed something were stopped")
    for p in last["patches"]:
        print(f"  change: {p.says}")
    for p in last["pictures"]:
        print(f"  picture: my/pictures/{p}")
    for i in last["items"][:20]:
        print(f"  - {i['title'][:90]}  {i['link']}")
    return 0


def overview() -> int:
    store = Store()
    for job in work.jobs():
        last = store.last(job.name)
        print(f"{job.name}\n    {job.title}\n    {last['at'] + ', ' + SAYS[last['status']] if last else 'not run yet'}")
    return 0


def teach(name: str, address: str) -> int:
    if not name.replace("-", "").isalnum():
        raise SystemExit("use only letters, digits and dashes in the name")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        try:
            lesson(browser, name, address, Terminal())
        except (OSError, ValueError, Error, Stopped) as e:
            raise SystemExit(f"Not saved: {str(e).splitlines()[0] if str(e) else 'stopped'}") from None
    print(f"Saved. Run it with: python -m app run {name}")
    return 0


def main(*args: str) -> int:
    sys.stdout.reconfigure(errors="replace")
    command, rest = (args[0], list(args[1:])) if args else ("", [])
    if not command:
        return overview()
    if command in ("help", "--help", "-h"):
        print(__doc__)
        return 0
    if command == "open":
        from .web import serve
        return serve(open_browser="--quiet" not in rest)
    if command == "run":
        values = dict(a.split("=", 1) for a in rest if "=" in a)
        names = [a for a in rest if "=" not in a]
        if values and len(names) != 1:
            raise SystemExit("name one task when giving values")
        return run_tasks(names, values)
    try:
        if command == "teach" and len(rest) == 2:
            return teach(*rest)
        if command == "show" and rest:
            return show(" ".join(rest))
        if command == "approve" and rest:
            work.approve(Store().last(" ".join(rest)))
            print("Approved and saved.")
            return 0
        if command == "undo" and len(rest) == 1:
            print(f"{rest[0]} is back at version {undo(rest[0])}")
            return 0
        if command == "keep" and rest:
            words = options(rest[0], keep=" ".join(rest[1:]).split(",")).collect.keep
            print(f"{rest[0]} shows {'only items with: ' + ', '.join(words) if words else 'everything'}")
            return 0
        if command == "also" and len(rest) > 1 and all("=" in a for a in rest[1:]):
            add_also(rest[0], dict(a.split("=", 1) for a in rest[1:]))
            print(f"{rest[0]} will also run with {' '.join(rest[1:])}")
            return 0
    except KeyError as e:
        raise SystemExit(f"no task called {e.args[0]}") from None
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
