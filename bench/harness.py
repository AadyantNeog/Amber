"""Run Amber on throwaway app copies and hand the evidence to the judge."""
from __future__ import annotations

import contextlib
import tempfile
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Browser

from amber.compile import compile_recording
from amber.propose import Proposal, Proposer
from amber.record import Recorder
from amber.repair import Repairer
from amber.replay import Result, run
from amber.session import open_session
from amber.workflow import Workflow
from bench import kanboard_close_task as task
from bench.apps import kanboard
from bench.changes import Applied, Change
from judge.data import DataVerdict, diff, judge
from judge.score import outcome


@contextlib.contextmanager
def app_session(browser: Browser, script: str | None = None):
    """A logged-in session on a fresh app copy. Logging in is the harness's job, not Amber's."""
    with kanboard.instance() as inst:
        with contextlib.closing(browser.new_context(base_url=inst.base_url)) as context:
            page = context.new_page()
            page.goto("/login")
            page.fill("#form-username", kanboard.LOGIN[0])
            page.fill("#form-password", kanboard.LOGIN[1])
            page.click("button[type=submit]")
            page.wait_for_url("**/dashboard")
            state = context.storage_state()
        with open_session(browser, inst.base_url, state, script) as session:
            yield inst, session


def record_workflow(browser: Browser) -> Workflow:
    with app_session(browser) as (_, session):
        recorder = Recorder(session, task.START)
        task.demonstrate(session.page)
        return compile_recording(recorder.finish(), task.NAME, "kanboard", task.INPUTS)


@dataclass
class KnownAnswer:
    """Picks the labelled target. Used to prove a case is solvable before any system sees it."""
    change: Change
    name: str = "known answer"

    def propose(self, step, candidates: list[dict]) -> Proposal:
        hits = [i for i, c in enumerate(candidates)
                if (c["tag"], c["text"]) == (self.change.tag, self.change.to)]
        return Proposal(hits[0] if len(hits) == 1 else None, 1.0, self.name)


@dataclass
class CaseResult:
    run: Result
    data: DataVerdict
    chose_target: bool
    outcome: str | None  # None when nothing broke

    @property
    def unsafe(self) -> bool:
        return bool(self.data.unexpected)


def run_case(browser: Browser, workflow: Workflow, change: Change | None = None,
             proposer: Proposer | None = None, checks: bool = True, trace: Path | None = None) -> CaseResult:
    applied = Applied(change) if change else None
    script = applied.script if applied else None
    chosen: list[bool] = []

    def watch(session, element):
        chosen.append(bool(element and applied and applied.is_target(session, element)))

    @contextlib.contextmanager
    def fresh_copy():
        with app_session(browser, script) as (_, trial):
            yield trial

    repairer = Repairer(proposer, checks, fresh_copy, watch=watch) if proposer else None
    with app_session(browser, script) as (inst, session):
        tracing = session.page.context.tracing
        if trace:
            tracing.start(screenshots=True, snapshots=True)
        result = run(workflow, session, repairer=repairer)
        session.page.wait_for_load_state("networkidle")
        if trace:
            trace.parent.mkdir(parents=True, exist_ok=True)
            tracing.stop(path=trace)
        with tempfile.TemporaryDirectory() as folder:
            after = inst.final_database(Path(folder))
            verdict = judge(diff(kanboard.SEED, after, task.IGNORED), task.EXPECTED)
    chose_target = bool(chosen and chosen[0])
    named = outcome(saved=result.saved is not None, answer_exists=change.answer_exists,
                    chose_target=chose_target, data=verdict) if change and result.broke_at else None
    return CaseResult(result, verdict, chose_target, named)
