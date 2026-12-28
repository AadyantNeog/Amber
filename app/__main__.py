"""Amber, for tasks that read a website and collect a list.

python -m app                          list the tasks and how their last run went
python -m app teach NAME ADDRESS       show Amber a new task in a browser window
python -m app run [NAME ...]           run some tasks, or all of them, and list what is new
python -m app run NAME search=robots   run once with another value
python -m app also NAME company=notion run it with this value too, every time
python -m app show NAME                the last run in detail
python -m app approve NAME             accept the last run's results and changes
python -m app undo NAME                go back to the version before the last change
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from playwright.sync_api import sync_playwright

from .engine import Report, run_patiently
from .store import Store
from .task import MINE, Task, add_also, also, everything, folder, save, undo, variant
from .teach import interactive

SAYS = {"ok": "ok", "repaired": "ok, after a repair", "check": "PLEASE CHECK", "failed": "FAILED"}


Job = tuple[Task, dict[str, str]]


def _one(jobs: list[Job]) -> list[tuple[Job, Report, str]]:
    """The runs on one site, one after another, so that its pause between pages is kept."""
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for task, values in jobs:
            where = f"{re.sub(r'[^\w=-]+', '_', variant(task.name, values))}/{datetime.now():%Y-%m-%d_%H%M%S}"
            try:
                report = run_patiently(browser, task, values, MINE / "pictures" / where)
            except (OSError, ValueError) as e:
                report = Report(task.name, "failed", str(e), values=values)
            out.append(((task, values), report, where))
        browser.close()
    return out


def run_tasks(names: list[str], values: dict[str, str]) -> int:
    known, more, store = everything(), also(), Store()
    if missing := [n for n in names if n not in known]:
        raise SystemExit(f"no task called {', '.join(missing)}. Known: {', '.join(known)}")
    by_site: dict[str, list[Job]] = {}
    for n in names or known:
        by_site.setdefault(known[n].site, []).extend([(known[n], values)] if values else [(known[n], {}), *((known[n], v) for v in more.get(n, []))])
    with ThreadPoolExecutor(3) as pool:
        done = [x for part in pool.map(_one, by_site.values()) for x in part]
    page = [f"# New on {datetime.now():%d %B %Y, %H:%M}\n"]
    for (task, own), report, where in done:
        name = variant(task.name, own)
        title = task.title + (f", with {', '.join(own.values())} instead" if own else "")
        if report.status == "repaired":
            # Read again: another run in this batch may already have saved the same repair.
            save(everything()[task.name].patched(report.patches, report.values, "Amber"))
        _, new = store.add(report, where, name)
        found = f"{len(report.items)} found, {len(new)} new" if report.status != "failed" else ""
        print(f"\n{title}: {SAYS[report.status]}{', ' + found if found else ''} ({report.seconds:.0f} s)")
        if report.note:
            print(f"  {report.note}")
        if report.status == "check":
            for p in report.patches:
                print(f"  would save: {p.says}")
            print(f"  See my/pictures/{where}. If it is right: python -m app approve {name}")
        if report.items:
            store.write_csv(name, report.items)
        for i in new[:5]:
            print(f"  - {i['title'][:100]}")
        if len(new) > 5:
            print(f"  ... and {len(new) - 5} more")
        page += [f"\n## {title}\n", f"{SAYS[report.status]}. {found}\n", *([f"> {_safe(report.note)}\n"] if report.note else []),
                 *(f"- [{_safe(i['title'])}](<{i['link']}>)  \n  {_safe(i['detail'][:200])}" if i["link"] else f"- {_safe(i['title'])}" for i in new)]
    (MINE / "new.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    print("\nEverything new is listed in my/new.md, and full lists are in my/results.")
    return any(r.status == "failed" for _, r, _ in done)


def _safe(text: str) -> str:
    """Text from a website, so that it cannot add links or pictures of its own to the page."""
    return "".join("\\" + c if c in "\\`*_[]()<>!#|" else c for c in text)


def show(name: str) -> int:
    last = Store().last(name)
    if not last:
        raise SystemExit(f"{name} has not been run yet")
    print(f"{name}, {last['at']}: {SAYS[last['status']]}{' (approved)' if last['approved'] else ''}\n  {last['note']}\n  ended at {last['address']}")
    print(f"  {last['blocked']} requests that could have changed something were stopped")
    for p in last["patches"]:
        print(f"  change: {p.says}")
    for p in last["pictures"]:
        print(f"  picture: my/pictures/{p}")
    for i in last["items"][:20]:
        print(f"  - {i['title'][:90]}  {i['link']}")
    return 0


def approve(name: str) -> int:
    store, tasks = Store(), everything()
    last = store.last(name)
    if not last or last["status"] != "check" or last["approved"]:
        raise SystemExit(f"{name} has nothing waiting for approval")
    if last["patches"]:
        save(tasks[name.split(" ")[0]].patched(last["patches"], last["input"], "you"))
    store.approve(last)
    print(f"Approved. {len(last['patches'])} changes saved, {len(last['items'])} items marked as seen.")
    return 0


def overview() -> int:
    store, extra = Store(), also()
    for name, task in everything().items():
        last = store.last(name)
        own = " (yours)" if (folder() / f"{name}.yaml").exists() else ""
        for v in extra.get(name, []):
            own += f"\n{'':<24}and with {', '.join(v.values())}"
        print(f"{name:<24}{task.title}{own}\n{'':<24}{last['at'] + ', ' + SAYS[last['status']] if last else 'not run yet'}")
    return 0


def main(*args: str) -> int:
    sys.stdout.reconfigure(errors="replace")
    command, rest = (args[0], list(args[1:])) if args else ("", [])
    if not command:
        return overview()
    if command == "run":
        values = dict(a.split("=", 1) for a in rest if "=" in a)
        names = [a for a in rest if "=" not in a]
        if values and len(names) != 1:
            raise SystemExit("name one task when giving values")
        return run_tasks(names, values)
    if command == "teach" and len(rest) == 2:
        if not rest[0].replace("-", "").isalnum():
            raise SystemExit("use only letters, digits and dashes in the name")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            try:
                task = interactive(browser, *rest)
            except (OSError, ValueError) as e:
                raise SystemExit(f"Not saved: {e}") from None
        print(f"Saved. Run it with: python -m app run {task.name}")
        return 0
    if command in ("show", "approve") and rest:
        return {"show": show, "approve": approve}[command](" ".join(rest))
    if command == "undo" and len(rest) == 1:
        try:
            print(f"{rest[0]} is back at version {undo(rest[0])}")
        except FileNotFoundError as e:
            raise SystemExit(str(e)) from None
        return 0
    if command == "also" and len(rest) > 1 and rest[0] in everything() and all("=" in a for a in rest[1:]):
        try:
            add_also(rest[0], dict(a.split("=", 1) for a in rest[1:]))
        except ValueError as e:
            raise SystemExit(str(e)) from None
        print(f"{rest[0]} will also run with {' '.join(rest[1:])}")
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
