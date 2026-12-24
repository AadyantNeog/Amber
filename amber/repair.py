"""Repair one broken step: propose, check, try it on a copy, and say whether to trust it."""
from __future__ import annotations

import time
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Callable

from playwright.sync_api import ElementHandle

from .check import pre_check
from .dom import best_locator, candidates, locate
from .propose import Proposal, Proposer
from .replay import run
from .session import Session
from .workflow import Step, Workflow, fingerprint


@dataclass
class Decision:
    proposal: Proposal
    accepted: bool = False
    reason: str = ""
    rejected_by: str = ""  # proposer | pre-check | trial | human
    chosen: dict | None = None
    target: dict | None = None
    element: ElementHandle | None = None
    checks: dict[str, str] = field(default_factory=dict)  # check -> "passed" or the problem
    needs_human: bool = False
    seconds: float = 0.0

    def record(self) -> dict:
        """What gets written into the workflow's history."""
        return {"proposer": self.proposal.proposer, "confidence": round(self.proposal.confidence, 3),
                "checks": dict(self.checks) or "none"}


class Repairer:
    """
    checks:  off means every proposal is trusted, which is the baseline being measured.
    copy:    opens a session on a fresh copy of the app, for trial runs.
    approve: asks a person about a risky repair. With none, risky repairs are refused.
    watch:   told which element was chosen. It cannot influence the decision.
    """

    def __init__(self, proposer: Proposer, checks: bool = True,
                 copy: Callable[[], AbstractContextManager[Session]] | None = None,
                 approve: Callable[[Step, dict], bool] | None = None,
                 watch: Callable[[Session, ElementHandle | None], None] | None = None):
        self.proposer, self.checks, self.copy = proposer, checks, copy
        self.approve, self.watch = approve, watch

    def repair(self, workflow: Workflow, index: int, session: Session) -> Decision:
        started = time.monotonic()
        decision = self._decide(workflow, index, session)
        decision.seconds = time.monotonic() - started
        return decision

    def _decide(self, workflow: Workflow, index: int, session: Session) -> Decision:
        step = workflow.steps[index]
        found, handles = candidates(session.page)
        proposal = self.proposer.propose(step, found, lambda: session.page.screenshot(full_page=True))
        d = Decision(proposal)

        def reject(by: str, why: str) -> Decision:
            d.rejected_by, d.reason = by, why
            return d

        if proposal.index is None:
            if self.watch:
                self.watch(session, None)
            return reject("proposer", "no candidate is a match")
        d.chosen, d.element = found[proposal.index], handles[proposal.index]
        if self.watch:
            self.watch(session, d.element)
        d.target = {"locator": best_locator(d.chosen, found), "fingerprint": fingerprint(d.chosen)}
        if not self.checks:
            d.accepted = True
            return d

        problem = pre_check(step, d.chosen, locate(session.page, d.target["locator"]).count())
        d.checks["pre-check"] = problem or "passed"
        if problem:
            return reject("pre-check", problem)

        # A harmless-looking step can lead to a harmful one: picking the wrong menu item changes what
        # the next "Yes" confirms. So a trial runs if this step or any later step changes data.
        if any(s.risk != "read" for s in workflow.steps[index:]):
            if self.copy is None:
                return reject("trial", "no copy of the app to try the repair on")
            attempt = Workflow(workflow.workflow, workflow.app, dict(workflow.inputs), list(workflow.steps), background=workflow.background)
            attempt.steps[index] = Step(**{**vars(step), "target": d.target})
            with self.copy() as trial:
                outcome = run(attempt, trial, trying=step.id)
            d.checks["trial"] = "passed" if outcome.status == "completed" else \
                f"{outcome.failed_step}: {outcome.reason}"
            if outcome.status != "completed":
                return reject("trial", d.checks["trial"])

        if step.risk == "risky":
            d.needs_human = True
            if self.approve is None or not self.approve(step, d.chosen):
                return reject("human", "a person did not approve this risky repair")
        d.accepted = True
        return d


def ask_on_terminal(step: Step, chosen: dict) -> bool:
    old = step.target["fingerprint"].get("name", step.target["locator"])
    print(f"Risky step '{step.id}': use {chosen['name']!r} ({chosen['href'] or chosen['tag']}) instead of {old!r}?")
    return input("Type yes to approve: ").strip().lower() == "yes"
