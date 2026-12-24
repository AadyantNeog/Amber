"""Run Amber on throwaway app copies and hand the evidence to the judge."""
from __future__ import annotations

import contextlib
import tempfile
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from playwright.sync_api import Browser

from amber.compile import compile_recording, prove
from amber.record import Recorder
from amber.repair import Repairer
from amber.replay import Result, run
from amber.session import open_session
from amber.workflow import Workflow, load
from bench.apps.catalog import APPS
from bench.apps.common import instance, log_in, unpack_database
from bench.apps.data import data_for
from bench.tasks import TASKS, Task, perform
from judge.data import DataVerdict, diff, judge

WORKFLOWS = Path(__file__).resolve().parents[1] / "workflows"


def workflow(task: Task) -> Workflow:
    return load(WORKFLOWS / f"{task.name}.yaml")


@contextlib.contextmanager
def app_session(browser: Browser, app: str, version: str | None = None, script: str | None = None,
                data: bytes | None = None):
    """A logged-in session on a fresh app copy. Logging in is the harness's job, not Amber's."""
    spec = APPS[app]
    version = version or spec.base
    with instance(spec, version, data or data_for(app, version)) as inst:
        with open_session(browser, inst.base_url, log_in(browser, inst), script) as session:
            yield inst, session


@contextlib.contextmanager
def _only_session(*args):
    with app_session(*args) as (_, session):
        yield session


def judge_data(inst, session, task: Task, version: str, data: bytes | None = None) -> DataVerdict:
    """Compare the app's final data with what it held before the run."""
    app = APPS[task.app]
    session.page.wait_for_timeout(1000 * app.saves_late.get(version, 0))
    with tempfile.TemporaryDirectory() as folder:
        for name in ("before", "after"):
            (Path(folder) / name).mkdir()
        before = unpack_database(app, data or data_for(task.app, version), Path(folder) / "before")
        after = inst.final_database(Path(folder) / "after")
        return judge(diff(before, after, app.noise), 
                     list(task.expected_on.get(version, task.expected)), list(task.allowed))


def record(browser: Browser, task: Task) -> tuple[Workflow, DataVerdict, list[str]]:
    """Record a task, prove the recording replays, and check that doing it by hand was judged right."""
    version = APPS[task.app].base
    with app_session(browser, task.app) as (inst, session):
        recorder = Recorder(session, task.start)
        perform(session, task)
        recording = recorder.finish()
        verdict = judge_data(inst, session, task, version)
    made = compile_recording(recording, task.name, task.app, task.inputs, APPS[task.app].background)
    moved = prove(made, recording, partial(_only_session, browser, task.app))
    return made, verdict, moved


@dataclass
class Outcome:
    run: Result
    data: DataVerdict
    picked: object = None  # what `watch` returned for the chosen element, if a repair was tried


def run_task(browser: Browser, task: Task, version: str | None = None, script: str | None = None,
             proposer=None, checks: bool = True, watch=None, made: Workflow | None = None,
             trace: Path | None = None, repairer: Repairer | None = None, before_stop=None,
             data: bytes | None = None) -> Outcome:
    version = version or APPS[task.app].base
    picked: list = []
    repairer = repairer or proposer and Repairer(
        proposer, checks, partial(_only_session, browser, task.app, version, script, data),
        # The spec scores risky repairs as if the person approved them, so mistakes stay Amber's.
        approve=lambda *_: True,
        watch=lambda session, element: picked.append(watch(session, element) if watch else None))
    with app_session(browser, task.app, version, script, data) as (inst, session):
        if trace:
            session.page.context.tracing.start(screenshots=True, snapshots=True)
        result = run(made or workflow(task), session, repairer=repairer)
        session.settle()
        if before_stop:
            before_stop(session)
        if trace:
            trace.parent.mkdir(parents=True, exist_ok=True)
            session.page.context.tracing.stop(path=trace)
        verdict = judge_data(inst, session, task, version, data)
    return Outcome(result, verdict, picked[0] if picked else None)
