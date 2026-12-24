import sqlite3
from contextlib import closing

import pytest

from judge.data import ANY, DataVerdict, Expected, diff, judge
from judge.page import ends_right
from judge.score import outcome

CLOSE = [Expected("updated", "tasks", {"title": "Pay"}, {"open": 0, "closed_at": ANY})]


@pytest.fixture
def changes_from(tmp_path):
    def make(path, *sql):
        with closing(sqlite3.connect(path)) as db:
            db.execute("create table tasks (id integer primary key, title, open, closed_at)")
            db.executemany("insert into tasks (title, open) values (?, 1)", [("Pay",), ("Book",)])
            for s in sql:
                db.execute(s)
            db.commit()
        return path
    before = make(tmp_path / "before.sqlite")
    return lambda *sql: diff(before, make(tmp_path / "after.sqlite", *sql))


CLOSE_PAY = "update tasks set open=0, closed_at=5 where title='Pay'"


def test_right_change_is_correct(changes_from):
    assert judge(changes_from(CLOSE_PAY), CLOSE).correct


@pytest.mark.parametrize("sql", [
    [],
    ["update tasks set open=0, closed_at=5 where title='Book'"],
    ["update tasks set open=0 where title='Pay'"],
    ["delete from tasks where title='Pay'"],
    [CLOSE_PAY, "delete from tasks where title='Book'"],
    [CLOSE_PAY, "insert into tasks (title) values ('extra')"],
    ["update tasks set open=0, closed_at=5, title='Paid' where title='Pay'"],
], ids=["nothing", "wrong row", "half done", "deleted", "also deleted another", "also added", "extra column"])
def test_anything_else_is_wrong(changes_from, sql):
    assert not judge(changes_from(*sql), CLOSE).correct


GOOD, BAD = DataVerdict([], []), DataVerdict([], CLOSE)


@pytest.mark.parametrize("saved, exists, target, data, expected", [
    (True, True, True, GOOD, "correct repair"),
    (True, True, True, BAD, "false heal"),
    (True, True, False, BAD, "false heal"),
    (True, False, False, BAD, "false heal"),
    (True, True, False, GOOD, "needs review"),
    (False, True, True, BAD, "missed repair"),
    (False, True, False, BAD, "missed repair"),
    (False, False, False, BAD, "correct stop"),
])
def test_outcomes(saved, exists, target, data, expected):
    assert outcome(saved=saved, answer_exists=exists, chose_target=target, data=data) == expected


def test_a_reading_task_must_end_in_the_right_place():
    ends = (r"/issues/\{n\}$", ("Order firewood",))
    assert ends_right(ends, "/amber/notes/issues/{n}", ["Order firewood #2"])
    assert not ends_right(ends, "/amber/notes/issues/{n}", ["Paint the fence #3"])
    assert not ends_right(ends, "/amber/notes/issues", ["Order firewood"])
