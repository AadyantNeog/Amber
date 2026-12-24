"""The first workflow: how it is recorded, how its page is changed, and what it should do.

The expected change below was written by hand from what Kanboard's database shows after a person
closes a task. Nothing in amber/ can read it.
"""
from __future__ import annotations

from bench.changes import Change
from judge.data import ANY, Expected

NAME = "kanboard-close-task"
INPUTS = {"task_title": "Pay invoice"}
START = "/board/1"

# Login records, and daily totals that Kanboard works out from the tasks. The totals get a new row
# each day, so expecting a particular change to them would only pass on the day the seed was made.
IGNORED = frozenset({"sessions", "remember_me", "last_logins", "project_daily_stats",
                     "project_daily_column_stats"})

EXPECTED = [
    Expected("updated", "tasks", {"title": "Pay invoice", "is_active": 1},
             {"is_active": 0, "date_completed": ANY}, optional={"date_modification": ANY}),
    Expected("added", "project_activities", {"event_name": "task.close", "task_id": 2}),
    Expected("updated", "projects", {"id": 1}, {"last_modified": ANY}),
]

CHANGES = [
    Change("reword-close", "reword", "a", "Close this task", to="Mark as complete"),
    Change("remove-close", "remove", "a", "Close this task"),
]


def demonstrate(page) -> None:
    """The clicks a person makes. The recorder watches the page, not this script."""
    page.get_by_role("link", name="Pay invoice", exact=True).click()
    page.get_by_role("link", name="Close this task", exact=True).click()
    page.get_by_role("button", name="Yes", exact=True).click()
    page.get_by_text("Status: closed").wait_for()
