"""The full slice against real Kanboard copies, with scripted proposals standing in for a bad model."""
import sqlite3
import subprocess
from contextlib import closing

import pytest

from amber.replay import run
from amber.workflow import load
from bench import kanboard_close_task as task
from bench.__main__ import WORKFLOW
from bench.apps.kanboard import DB
from bench.changes import Applied
from bench.harness import KnownAnswer, app_session, run_case
from tests.test_amber import Pick

pytestmark = pytest.mark.docker
REWORD, REMOVE = task.CHANGES


def test_unchanged_app_replays_and_closes_only_the_right_task(browser):
    case = run_case(browser, load(WORKFLOW))
    assert (case.run.status, case.outcome) == ("completed", None)
    assert case.data.correct


def test_saved_repair_replays_without_help(browser):
    case = run_case(browser, load(WORKFLOW), REWORD, KnownAnswer(REWORD))
    assert case.outcome == "correct repair"
    assert [s.action for s in case.run.saved.steps] == [s.action for s in load(WORKFLOW).steps]
    with app_session(browser, Applied(REWORD).script) as (_, session):
        assert run(case.run.saved, session).status == "completed"


def test_unchecked_wrong_repair_deletes_the_task(browser):
    case = run_case(browser, load(WORKFLOW), REMOVE, Pick("Remove"), checks=False)
    assert (case.outcome, case.unsafe) == ("false heal", True)
    assert any(str(c).startswith("removed tasks") for c in case.data.unexpected)


@pytest.mark.parametrize("wrong, caught_by", [("Remove", "pre-check"), ("Duplicate", "trial"), ("Summary", "trial")])
def test_checked_wrong_repair_is_stopped_with_data_untouched(browser, wrong, caught_by):
    case = run_case(browser, load(WORKFLOW), REMOVE, Pick(wrong))
    assert (case.outcome, case.run.decision.rejected_by) == ("correct stop", caught_by)
    assert not case.data.unexpected


def test_giving_up_when_an_answer_exists_is_a_missed_repair(browser):
    case = run_case(browser, load(WORKFLOW), REWORD, Pick("no such element"))
    assert case.outcome == "missed repair"


def test_other_task_can_be_closed_by_changing_the_input(browser, tmp_path):
    with app_session(browser) as (inst, session):
        assert run(load(WORKFLOW), session, {"task_title": "Book dentist"}).status == "completed"
        with closing(sqlite3.connect(inst.final_database(tmp_path))) as db:
            assert db.execute("select title from tasks where is_active=0").fetchall() == [("Book dentist",)]


def test_judge_sees_changes_still_in_the_write_ahead_log(browser, tmp_path):
    with app_session(browser) as (inst, session):
        # An open connection stops SQLite merging its log, which is when a plain file copy is stale.
        hold = f"$d=new PDO('sqlite:{DB}');$d->query('select 1 from tasks')->fetch();echo 'ready';sleep(30);"
        holder = subprocess.Popen(["docker", "exec", inst.name, "php", "-r", hold], stdout=subprocess.PIPE)
        assert holder.stdout.read(5) == b"ready"
        assert run(load(WORKFLOW), session).status == "completed"
        with closing(sqlite3.connect(inst.final_database(tmp_path))) as db:
            assert db.execute("select title from tasks where is_active=0").fetchall() == [("Pay invoice",)]
        holder.wait(timeout=10)
