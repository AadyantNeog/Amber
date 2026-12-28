"""Running tasks and answering what they ask, the same way from the command line and the web page."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from playwright.sync_api import Error, sync_playwright

from . import collect
from .engine import Report, run_patiently
from .store import Store, plain_name
from .task import Patch, Task, also, called, everything, save, variant

_saving = threading.Lock()


@dataclass
class Job:
    task: Task
    values: dict[str, str]  # only those that differ from the task's own

    @property
    def name(self) -> str:
        return variant(self.task.name, self.values)

    @property
    def title(self) -> str:
        return called(self.task.title, {**self.task.workflow.inputs, **self.values}, self.values)


@dataclass
class Done:
    job: Job
    report: Report
    run: int
    new: list[dict]  # never seen before, and with the words the person wants
    pictures: str


def jobs(names: list[str] | None = None, home: Path | None = None) -> list[Job]:
    """Every task, with each set of values it should run with. `names` picks some, by task or by exact run."""
    more = also(home)
    every = [Job(t, v) for t in everything(home).values() for v in ({}, *more.get(t.name, []))]
    return [j for j in every if j.name in names or j.task.name in names] if names else every


def run_jobs(wanted: list[Job], home: Path | None = None, tell: Callable[[Job, str], None] = lambda *_: None) -> list[Done]:
    """Run them, at most three sites at a time. Runs on one site wait for each other, to keep its pause."""
    store = Store(home)
    by_site: dict[str, list[Job]] = {}
    for j in wanted:
        by_site.setdefault(j.task.site, []).append(j)

    def one_site(some: list[Job]) -> list[Done]:
        out = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for job in some:
                tell(job, "running")
                try:
                    out.append(_one(browser, job, store, home))
                finally:
                    tell(job, "done")
            browser.close()
        return out

    with ThreadPoolExecutor(3) as pool:
        return [d for part in pool.map(one_site, by_site.values()) for d in part]


def _one(browser, job: Job, store: Store, home: Path | None) -> Done:
    where = f"{plain_name(job.name)}/{datetime.now():%Y-%m-%d_%H%M%S}"
    task = everything(home).get(job.task.name, job.task)  # a run just before may have repaired it
    try:
        report = run_patiently(browser, task, job.values, store.home / "pictures" / where)
    except (OSError, ValueError, Error) as e:
        report = Report(task.name, "failed", str(e).splitlines()[0], values=job.values)
    if report.status == "repaired":
        change(task.name, report.patches, report.values, "Amber", home)
    run, new = store.add(report, where, job.name)
    if report.status in ("ok", "repaired"):
        store.write_csv(job.name, collect.kept(task.collect, report.items))
    return Done(job, report, run, collect.kept(task.collect, new), where)


def change(name: str, patches: list[Patch], values: dict[str, str], by: str, home: Path | None = None) -> Task:
    with _saving:
        task = everything(home)[name].patched(patches, values, by)
        save(task, home)
    return task


def waiting(run: dict | None) -> bool:
    return bool(run) and run["status"] == "check" and not run["answer"]


def approve(run: dict, home: Path | None = None) -> None:
    if not waiting(run):
        raise ValueError("there is nothing waiting for approval")
    if run["patches"]:
        change(run["task"].split(" ")[0], run["patches"], run["input"], "you", home)
    Store(home).answer(run, "approved")
