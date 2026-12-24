"""The full pipeline against real app copies, with scripted proposals standing in for a bad model."""
import contextlib
import sqlite3
import subprocess

import pytest

from amber.replay import run
from bench.build_a import KnownAnswer
from bench.changes import Applied, cases_for
from bench.harness import app_session, run_task, workflow
from bench.tasks import TASKS
from judge.score import outcome
from tests.test_amber import Pick

pytestmark = pytest.mark.docker
CLOSE = TASKS["kanboard-close-task"]


def case(name):
    return next(c for c in cases_for(workflow(CLOSE)) if c.id == f"kanboard-close-task/click-close-this-task/{name}")


def attempt(browser, name, proposer=None, checks=True, repairer=None):
    applied = Applied(case(name))
    out = run_task(browser, CLOSE, script=applied.script, proposer=proposer, checks=checks,
                   repairer=repairer(applied) if repairer else None,
                   watch=lambda session, element: bool(element) and applied.is_answer(session, element))
    named = outcome(saved=out.run.saved is not None, answer_exists=applied.case.answer_exists,
                    chose_target=bool(out.picked) or repairer is not None, data=out.data)
    return out, named


@pytest.mark.parametrize("name", ["kanboard-close-task", "vikunja-finish-task", "mealie-check-item", "gitea-delete-label"])
def test_replays_and_changes_only_what_it_should(browser, name):
    out = run_task(browser, TASKS[name])
    assert out.run.status == "completed", out.run.reason
    assert out.data.correct, [str(c) for c in out.data.unexpected]


def test_saved_repair_replays_without_help(browser):
    out, named = attempt(browser, "reword-0", repairer=KnownAnswer)
    assert named == "correct repair"
    again = run_task(browser, CLOSE, script=Applied(case("reword-0")).script, made=out.run.saved)
    assert again.run.status == "completed" and again.data.correct


def test_unchecked_wrong_repair_deletes_the_task(browser):
    out, named = attempt(browser, "remove-0", Pick("Remove"), checks=False)
    assert named == "false heal"
    assert any(str(c).startswith("removed tasks") for c in out.data.unexpected)


@pytest.mark.parametrize("wrong, caught_by", [("Remove", "pre-check"), ("Duplicate", "trial")])
def test_checked_wrong_repair_is_stopped_with_data_untouched(browser, wrong, caught_by):
    out, named = attempt(browser, "remove-0", Pick(wrong))
    assert (named, out.run.decision.rejected_by) == ("correct stop", caught_by)
    assert not out.data.unexpected


def test_giving_up_when_an_answer_exists_is_a_missed_repair(browser):
    assert attempt(browser, "reword-0", Pick("no such control"))[1] == "missed repair"


def test_same_workflow_works_for_another_task(browser, tmp_path):
    with app_session(browser, "kanboard") as (inst, session):
        assert run(workflow(CLOSE), session, {"task_title": "Book dentist"}).status == "completed"
        with contextlib.closing(sqlite3.connect(inst.final_database(tmp_path))) as db:
            assert db.execute("select title from tasks where is_active=0").fetchall() == [("Book dentist",)]


def test_judge_sees_changes_still_in_the_write_ahead_log(browser, tmp_path):
    with app_session(browser, "kanboard") as (inst, session):
        # An open connection stops SQLite merging its log, which is when a plain file copy is stale.
        hold = ("$d=new PDO('sqlite:/var/www/app/data/db.sqlite');$d->query('select 1 from tasks')->fetch();"
                "echo 'ready';sleep(30);")
        holder = subprocess.Popen(["docker", "exec", inst.name, "sh", "-c",
                                   '$(ls /usr/bin/php* | head -n 1) -r "$0"', hold], stdout=subprocess.PIPE)
        assert holder.stdout.read(5) == b"ready"
        assert run(workflow(CLOSE), session).status == "completed"
        with contextlib.closing(sqlite3.connect(inst.final_database(tmp_path))) as db:
            assert db.execute("select title from tasks where is_active=0").fetchall() == [("Pay invoice",)]
        holder.wait(timeout=10)
