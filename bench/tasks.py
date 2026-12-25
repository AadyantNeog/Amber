"""Every workflow: how it is recorded, and what it must do to the app's data.

`does` is what a person clicks and types. The recorder watches the page, not this list.
`expected` and `allowed` were written by hand from what each app stores after the task is done
properly. Nothing in amber/ can read them. `allowed` covers bookkeeping that follows from the task.

The Vikunja and Mealie tasks come from the list of planned steps fixed in milestone 1b before any
upgrade was looked at, plus one read-only task per app.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from judge.data import ANY, Expected


@dataclass(frozen=True)
class Task:
    name: str
    app: str
    kind: str  # read | write | risky
    start: str
    does: tuple[tuple, ...]  # (action, role, name[, value]) or (action, css[, value]) with css "css=..."
    inputs: dict[str, str]
    expected: tuple[Expected, ...] = ()
    allowed: tuple[Expected, ...] = ()
    # Where a read-only task must end: part of the address, and text on screen. Written by hand.
    ends: tuple[str, tuple[str, ...]] | None = None
    expected_on: dict[str, tuple[Expected, ...]] = field(default_factory=dict)  # where a version differs


def added(table: str, **where) -> Expected:
    return Expected("added", table, where)


def removed(table: str, **where) -> Expected:
    return Expected("removed", table, where)


def updated(table: str, where: dict, optional: dict | None = None, **columns) -> Expected:
    return Expected("updated", table, where, columns, optional or {})


def link(name: str) -> tuple:
    return ("click", "link", name)


def button(name: str) -> tuple:
    return ("click", "button", name)


def click(css: str) -> tuple:
    return ("click", "css=" + css)


def fill(name: str, value: str) -> tuple:
    return ("fill", "textbox", name, value)


_RECIPE_PARTS = ("recipe_instructions", "recipe_nutrition", "recipe_settings", "recipes_ingredients",
                 "recipe_timeline_events")

TASKS = {t.name: t for t in (
    # Development apps
    Task("kanboard-close-task", "kanboard", "write", "/board/1",
         (link("Pay invoice"), link("Close this task"), button("Yes")), {"task_title": "Pay invoice"},
         (updated("tasks", {"title": "Pay invoice", "is_active": 1}, is_active=0, date_completed=ANY),
          updated("subtasks", {"task_id": 2}, status=2),  # its dialog says it closes these too
          added("project_activities", event_name="task.close", task_id=2)),
         (updated("project_daily_stats", {}, {"avg_lead_time": ANY, "avg_cycle_time": ANY}),
          added("project_daily_stats"), added("project_daily_column_stats"),
          updated("project_daily_column_stats", {}, {"total": ANY, "score": ANY}))),
    Task("kanboard-read-activity", "kanboard", "read", "/board/1",
         (link("Pay invoice"), link("Activity stream")), {"task_title": "Pay invoice"},
         ends=(r"/task/\{n\}/activity", ("Pay invoice",))),
    Task("gitea-create-issue", "gitea", "write", "/amber/notes",
         (link("Issues 3"), link("New Issue"), fill("Title", "Clean the gutters"), button("Create Issue")),
         {"issue_title": "Clean the gutters"},
         (added("issue", name="Clean the gutters", repo_id=1, is_closed=0),
          updated("repository", {"name": "notes"}, num_issues=4)),
         (added("action", op_type=6), added("issue_user"), added("issue_index"),
          updated("issue_index", {}, {"max_index": 4}), added("issue_content_history"))),
    Task("gitea-delete-label", "gitea", "risky", "/amber/notes",
         (link("Issues 3"), click("a[href='/amber/notes/labels']:visible"), link("Delete"), button("Yes")), {},
         (removed("label", name="urgent"),)),
    Task("gitea-read-issue", "gitea", "read", "/",
         (link("amber/notes"), link("Issues 3"), link("Order firewood")), {"issue_title": "Order firewood"},
         allowed=(updated("issue_user", {}, is_read=1),), ends=(r"/issues/\{n\}$", ("Order firewood", "Details to follow."))),  # opening an issue marks it as read
    # Test apps
    Task("vikunja-add-task", "vikunja", "write", "/",
         (link("Projects"), click("main a[href='/projects/2']"), fill("Add a new task…", "Buy stamps"), button("Add")),
         {"project": "Household", "task_title": "Buy stamps"},
         (added("tasks", title="Buy stamps", project_id=2, done=0),),
         (added("task_positions"), updated("task_positions", {}, {"position": ANY}), added("task_buckets"),
          updated("project_task_counters", {}, {"last_index": 4}), added("subscriptions", user_id=1))),
    Task("vikunja-finish-task", "vikunja", "write", "/",
         (click("aside a[href='/projects/2']"), link("Pay invoice"), button("Mark task done!")),
         {"project": "Household", "task_title": "Pay invoice"},
         (updated("tasks", {"title": "Pay invoice", "done": 0}, {"description": "<p></p>"}, done=1, done_at=ANY),),
         (updated("task_buckets", {}, {"bucket_id": ANY}), added("task_positions"),
          updated("task_positions", {}, {"position": ANY}))),
    Task("vikunja-prioritise-task", "vikunja", "write", "/projects/2",
         (link("Book dentist"), button("Set Priority"), ("select", "css=main select", "High")),
         {"task_title": "Book dentist"},
         # Its editor turns an empty description into an empty paragraph once it has had a second to load.
         (updated("tasks", {"title": "Book dentist"}, {"description": "<p></p>"}, priority=3),)),
    Task("vikunja-create-label", "vikunja", "write", "/",
         (link("Labels"), link("New label"), fill("Title", "garden"), button("Create")),
         {"label": "garden"}, (added("labels", title="garden", created_by_id=1),)),
    Task("vikunja-rename-project", "vikunja", "write", "/projects/2",
         (click(".project-title-dropdown button"), link("Edit"), fill("Project Title", "Cottage"), button("Save")),
         {"project": "Household", "new_title": "Cottage"},
         (updated("projects", {"title": "Household"}, {"description": "<p></p>"}, title="Cottage"),)),
    Task("vikunja-delete-project", "vikunja", "risky", "/projects/2",
         (click(".project-title-dropdown button"), link("Delete"), button("Do it!")), {"project": "Household"},
         (removed("projects", title="Household"), removed("tasks", title="Book dentist"),
          removed("tasks", title="Pay invoice"), removed("tasks", title="Pay insurance"),
          removed("task_comments", task_id=1)),
         tuple(removed(t) for t in ("project_views", "buckets", "task_positions", "task_buckets")),
         expected_on={"2.9.1": (updated("projects", {"title": "Household"}, deleted_at=ANY, deleted_by_id=1),)}),  # now has a trash
    Task("vikunja-read-task", "vikunja", "read", "/",
         (link("Projects"), click("main a[href='/projects/2']"), link("Book dentist")),
         {"project": "Household", "task_title": "Book dentist"},
         allowed=(updated("tasks", {"title": "Book dentist"}, description="<p></p>"),),  # opening a task is enough for that
         ends=(r"/tasks/\{n\}$", ("Book dentist", "Ask about Friday"))),
    Task("mealie-create-recipe", "mealie", "write", "/",
         (button("Create"), click("a[href$='/r/create/new']"), fill("Recipe Name", "Green curry"),
          click("main form button:has-text('Create'), main .v-card__actions button:has-text('Create')")),
         {"recipe": "Green curry"}, (added("recipes", name="Green curry"),),
         tuple(added(t) for t in _RECIPE_PARTS)),
    Task("mealie-edit-recipe", "mealie", "write", "/",
         (click("main a[href$='tomato-soup']"), click("main button.info:has(path[d^='M5,3C3.89'])"),
          fill("Description", "Good on cold days"), button("Save")),
         {"recipe": "Tomato soup", "description": "Good on cold days"},
         (updated("recipes", {"name": "Tomato soup"}, {"description_normalized": ANY}, description="Good on cold days"),)),
    Task("mealie-delete-recipe", "mealie", "risky", "/g/home/r/tomato-soup?edit=true",
         (button("Delete"), button("Confirm")), {"recipe": "Tomato soup"},
         (removed("recipes", name="Tomato soup"),), tuple(removed(t) for t in _RECIPE_PARTS)),
    Task("mealie-check-item", "mealie", "write", "/",
         (link("Shopping Lists"), link("Weekly shop"), click("main label:has-text('Milk')")),
         {"list": "Weekly shop", "item": "Milk"},
         (updated("shopping_list_items", {"note": "Milk"}, {"position": ANY}, checked=1),)),
    Task("mealie-rename-user", "mealie", "write", "/user/profile",
         (link("Manage User Profile"), fill("Full Name", "Amber Stone"), button("Update")),
         {"full_name": "Amber Stone"}, (updated("users", {"username": "amber"}, full_name="Amber Stone"),)),
    Task("mealie-read-list", "mealie", "read", "/",
         (link("Shopping Lists"), link("Weekly shop")), {"list": "Weekly shop"},
         ends=(r"/shopping-lists/", ("Milk",))),
)}


def perform(session, task: Task) -> None:
    """Do the task the way a person would, waiting for the page between actions."""
    for action, where, *rest in task.does:
        session.settle()
        if where.startswith("css="):
            target, value = session.page.locator(where[4:]).filter(visible=True), rest[0] if rest else None
        else:
            target = session.page.get_by_role(where, name=rest[0], exact=True).filter(visible=True)
            value = rest[1] if len(rest) > 1 else None
        if action == "click":
            target.first.click()
        elif action == "fill":
            target.first.fill(value)
            target.first.blur()
        else:
            target.first.select_option(label=value)
    session.settle()
