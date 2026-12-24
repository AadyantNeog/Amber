"""Set B labels: the right element for each step that a real upgrade breaks.

{(workflow, step): {version: answer}}. An answer is a list of locators for elements that would have
the same effect as the recorded one, or NONE when no single element does. "*" covers every version
not named. Proposed by Claude from the live pages; `confirmed_by` in sets/b.json stays empty until a
person has checked them.
"""
NONE: list = []


def role(kind: str, name: str) -> dict:
    return {"role": kind, "name": name}


HOUSEHOLD = [{"css": "a[href='/projects/2']"}]  # the menu entry and the project name beside a task
SHOPPING = [{"css": "a[href='/shopping-lists']"}]
MENU = {"1.0.0": [role("button", "Open project settings menu")],
        "2.9.1": [role("button", "Household Open project settings menu")]}

ANSWERS: dict[tuple[str, str], dict[str, list]] = {
    ("gitea-delete-label", "click-yes"): {"*": [role("button", "Confirm")]},
    ("gitea-read-issue", "click-amber-notes"): {"*": [{"css": "a[href='/amber/notes']"}]},
    ("vikunja-add-task", "fill-add-a-new-task"): {"*": [role("textbox", "Add a task…")]},
    ("vikunja-finish-task", "click-household"): {"*": HOUSEHOLD},
    # The button that revealed the priority list is gone: the list itself is now always shown.
    # Judgement call for the person confirming: opening that list has the same effect.
    ("vikunja-prioritise-task", "click-set-priority"): {"2.9.1": [role("combobox", "Priority")]},
    ("vikunja-prioritise-task", "select-select"): {"2.9.1": [role("combobox", "Priority")]},
    ("vikunja-rename-project", "click-button"): MENU,
    ("vikunja-rename-project", "fill-project-title"): {"*": [role("textbox", "Title")]},
    ("vikunja-delete-project", "click-button"): MENU,
    ("mealie-create-recipe", "click-create-create-a-recipe-manually"): {"*": [{"css": "a[href$='/r/create/new']"}]},
    ("mealie-edit-recipe", "fill-description"): {"*": [role("textbox", "Description Description")]},
    ("mealie-create-recipe", "fill-recipe-name"): {"*": [role("textbox", "Recipe Name Recipe Name")]},
    ("mealie-edit-recipe", "click-button"): {"*": [{"css": "main header button:has(path[d^='M5,3C3.89'])"}]},  # the pencil
    ("mealie-edit-recipe", "click-tomato-soup-rating-1-of-5rating-2-"): {"*": [{"css": "a[href='/g/home/r/tomato-soup']"}]},
    ("mealie-check-item", "click-shopping-lists"): {"*": SHOPPING},
    ("mealie-check-item", "click-milk"): {"v3.33.0": [role("checkbox", "1 Milk")],
                                         "v3.10.0": [{"css": "main .v-checkbox input"}]},
    ("mealie-read-list", "click-shopping-lists"): {"*": SHOPPING},
    ("mealie-rename-user", "fill-full-name"): {"*": [role("textbox", "Full Name Full Name")]},
}
