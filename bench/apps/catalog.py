"""The four apps: how to start, seed and log in to each, and which pages to read.

Candidate versions were picked by release date, before counting any breaks. The chosen ones were then
picked from the break counts, before any repair system had run on them.
"""
from __future__ import annotations

import uuid
from base64 import b64encode
from urllib.parse import urlencode

from .common import App, Instance, docker


def _seed_kanboard(inst: Instance) -> None:
    auth = "Basic " + b64encode(f"jsonrpc:{inst.app.env['API_AUTHENTICATION_TOKEN']}".encode()).decode()

    def call(method: str, **params):
        reply = inst.call("POST", "/jsonrpc.php", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                          Authorization=auth)
        assert reply.get("result"), f"{method}: {reply}"
        return reply["result"]

    project = call("createProject", name="Household")
    for title in ("Book dentist", "Pay invoice", "Pay insurance", "Renew passport"):
        call("createTask", project_id=project, title=title)
    call("createSubtask", task_id=2, title="Find the invoice number")
    call("createComment", task_id=2, user_id=1, content="Due on Friday")
    call("createCategory", project_id=project, name="Bills")


def _seed_gitea(inst: Instance) -> None:
    user, password = inst.app.login
    docker("exec", "-u", "git", inst.name, "gitea", "admin", "user", "create", "--admin", "--username", user,
           "--password", password, "--email", f"{user}@example.test", "--must-change-password=false")
    auth = {"Authorization": "Basic " + b64encode(f"{user}:{password}".encode()).decode()}
    api = lambda method, path, **body: inst.call(method, "/api/v1" + path, body, **auth)  # noqa: E731
    api("POST", "/user/repos", name="notes", auto_init=True, description="Household notes", default_branch="main")
    api("POST", "/user/repos", name="recipes", auto_init=True, default_branch="main")
    repo = f"/repos/{user}/notes"
    api("POST", repo + "/labels", name="urgent", color="#e11d21")
    api("POST", repo + "/milestones", title="January")
    for title in ("Fix the boiler", "Order firewood", "Paint the fence"):
        api("POST", repo + "/issues", title=title, body="Details to follow.")
    api("POST", repo + "/issues/1/comments", body="Called the plumber")


def _seed_vikunja(inst: Instance) -> None:
    user, password = inst.app.login
    inst.call("POST", "/api/v1/register", {"username": user, "password": password, "email": f"{user}@example.test"})
    token = inst.call("POST", "/api/v1/login", {"username": user, "password": password})["token"]
    api = lambda method, path, **body: inst.call(method, "/api/v1" + path, body, Authorization=f"Bearer {token}")  # noqa: E731
    project = api("PUT", "/projects", title="Household")["id"]
    for title in ("Book dentist", "Pay invoice", "Pay insurance"):
        api("PUT", f"/projects/{project}/tasks", title=title)
    api("PUT", "/labels", title="urgent", hex_color="e11d21")
    api("PUT", "/tasks/1/comments", comment="Ask about Friday")


def _seed_mealie(inst: Instance) -> None:
    user, password = "changeme@example.com", "MyPassword"  # the published first-run account
    token = inst.call("POST", "/api/auth/token", form=urlencode({"username": user, "password": password}).encode())
    api = lambda method, path, **body: inst.call(method, "/api" + path, body or None,  # noqa: E731
                                                 Authorization=f"Bearer {token['access_token']}")
    # Newer versions send the untouched default account to a setup wizard, so make it a real one.
    me = api("GET", "/users/self")
    api("PUT", f"/users/{me['id']}", **{**me, "email": "amber@example.test", "fullName": "Amber", "username": "amber"})
    for name in ("Tomato soup", "Flat bread"):
        api("POST", "/recipes", name=name)
    shopping = api("POST", "/groups/shopping/lists", name="Weekly shop")
    api("POST", "/groups/shopping/lists", name="Party")  # with one list, newer versions skip the overview
    api("POST", "/groups/shopping/items", shoppingListId=shopping["id"], note="Milk", quantity=1, isFood=False)


def _seed_ghost(inst: Instance) -> None:
    user, password = inst.app.login
    inst.call("POST", "/ghost/api/admin/authentication/setup/", {"setup": [
        {"name": "Amber", "email": user, "password": password, "blogTitle": "Household"}]}, Origin=inst.base_url)


def _seed_nothing(inst: Instance) -> None:
    """The first-run account comes from the environment, and these apps bring sample content."""


APPS = {a.name: a for a in (
    App("kanboard", "kanboard/kanboard", 80, "/var/www/app/data", "db.sqlite", ("admin", "admin"), "/login",
        "v1.2.30", ("v1.2.40", "v1.2.50", "v1.2.60"), ("v1.2.60",),
        ("/dashboard", "/projects", "/project/create", "/board/1", "/list/1", "/project/1", "/project/1/edit",
         "/task/2", "/task/2/edit", "/task/2 > Close this task", "/task/2 > Remove", "/task/2 > Add a comment",
         "/?controller=TaskCreationController&action=show&project_id=1&swimlane_id=1&column_id=1",
         "/user/show/1", "/users", "/settings"),
        _seed_kanboard, noise={"last_logins": (), "remember_me": (), "sessions": ()}, env={"API_AUTHENTICATION_TOKEN": "amber-local-only"}, memory="256m"),
    App("gitea", "gitea/gitea", 3000, "/data", "gitea/gitea.db", ("amber", "amber-local-only"), "/user/login",
        "1.20.6", ("1.22.3", "1.24.7", "1.27.3", "28.5.0"), ("1.22.3", "1.24.7", "28.5.0"),
        ("/", "/repo/create", "/amber/notes", "/amber/notes/issues", "/amber/notes/issues/new",
         "/amber/notes/issues/1", "/amber/notes/labels", "/amber/notes/milestones", "/amber/notes/milestones/new",
         "/amber/notes/settings", "/amber/notes/_new/main/", "/amber/notes/_edit/main/README.md",
         "/amber/notes/wiki", "/amber/notes/releases/new", "/user/settings", "/issues"),
        _seed_gitea, noise={"repo_indexer_status": (), "system_setting": (), "branch": (), "user": ("language", "last_login_unix")},
        secrets=("data/ssh", "data/git/.ssh", "data/gitea/jwt", "data/gitea/conf"), env={"GITEA__database__DB_TYPE": "sqlite3", "GITEA__security__INSTALL_LOCK": "true",
                          "GITEA__server__OFFLINE_MODE": "true"}),
    App("vikunja", "vikunja/vikunja", 3456, "/amber", "vikunja.db", ("amber", "amber-local-only"), "/login",
        "0.23.0", ("0.24.6", "1.0.0", "2.3.0", "2.9.1"), ("0.24.6", "1.0.0", "2.9.1"),
        ("/", "/projects", "/projects/new", "/projects/2", "/projects/2/settings/edit",
         "/projects/2/settings/archive", "/projects/2/settings/delete", "/projects/2/settings/share",
         "/tasks/1", "/tasks/by/upcoming", "/labels", "/labels/new", "/teams", "/teams/new", "/filters/new",
         "/user/settings/general"),
        _seed_vikunja, noise={"sessions": (), "users": ("frontend_settings", "language")},
        background=("POST /api/v1/user/token", "POST /api/v1/user/token/refresh"), owner=1000, single_page=True, moved={"/projects/2": ("/projects/2/5",)},
        env={"VIKUNJA_DATABASE_TYPE": "sqlite", "VIKUNJA_DATABASE_PATH": "/amber/vikunja.db",
             "VIKUNJA_FILES_BASEPATH": "/amber/files", "VIKUNJA_SERVICE_PUBLICURL": "{url}",
             "VIKUNJA_SERVICE_JWTSECRET": uuid.uuid5(uuid.NAMESPACE_DNS, "amber.local").hex},
        planned=(
            ("add task", "/", "link", "Projects"),
            ("add task", "/projects", "link", "Household"),
            ("add task", "/projects/2", "textbox", "Add a new task…"),
            ("add task", "/projects/2", "button", "Add"),
            ("finish task", "/", "link", "Household"),
            ("finish task", "/projects/2", "link", "Pay invoice"),
            ("finish task", "/tasks/1", "button", "Mark task done!"),
            ("prioritise task", "/projects/2", "link", "Book dentist"),
            ("prioritise task", "/tasks/1", "button", "Set Priority"),
            ("prioritise task", "/tasks/1", "button", "Add Labels"),
            ("prioritise task", "/tasks/1", "button", "Comment"),
            ("create label", "/", "link", "Labels"),
            ("create label", "/labels", "link", "New label"),
            ("create label", "/labels/new", "textbox", "Title"),
            ("create label", "/labels/new", "button", "Create"),
            ("rename project", "/projects/2/settings/edit", "textbox", "Project Title"),
            ("rename project", "/projects/2/settings/edit", "button", "Save"),
            ("delete project", "/projects/2/settings/edit", "button", "Delete"),
            ("delete project", "/projects/2/settings/delete", "button", "Do it!"),
        )),
    App("mealie", "ghcr.io/mealie-recipes/mealie", 9000, "/app/data", "mealie.db", ("amber@example.test", "MyPassword"),
        "/login", "v1.0.0", ("v1.12.0", "v2.8.0", "v3.10.0", "v3.33.0"),
        ("v2.8.0", "v3.10.0", "v3.33.0"),
        ("/", "/g/home", "/g/home/r/tomato-soup", "/g/home/r/tomato-soup?edit=true", "/g/home/r/create/new",
         "/g/home/r/create/url", "/shopping-lists", "/shopping-lists > Weekly shop", "/g/home > Create",
         "/g/home/r/tomato-soup?edit=true > Delete", "/group/mealplan/planner/view", "/g/home/cookbooks",
         "/g/home/recipes/categories", "/g/home/recipes/tags", "/user/profile", "/user/profile/edit",
         "/group", "/admin/site-settings"),
        _seed_mealie, single_page=True, saves_late={"v3.10.0": 7, "v3.33.0": 7}, secrets=("data/.secret",),
        moved={"/group/mealplan/planner/view": ("/household/mealplan/planner/view",)}, env={"ALLOW_SIGNUP": "false", "TZ": "UTC"}, memory="1g",
        planned=(
            ("create recipe", "/", "button", "Create"),
            ("create recipe", "/g/home/r/create/new", "textbox", "Recipe Name"),
            ("create recipe", "/g/home/r/create/new", "button", "Create Recipe"),
            ("edit recipe", "/", "link", "Tomato soup"),
            ("edit recipe", "/g/home/r/tomato-soup?edit=true", "textbox", "Description"),
            ("edit recipe", "/g/home/r/tomato-soup?edit=true", "textbox", "Servings"),
            ("edit recipe", "/g/home/r/tomato-soup?edit=true", "button", "Save"),
            ("delete recipe", "/g/home/r/tomato-soup?edit=true", "button", "Delete"),
            ("delete recipe", "/g/home/r/tomato-soup?edit=true > Delete", "button", "Confirm"),
            ("shopping", "/", "link", "Shopping Lists"),
            ("shopping", "/shopping-lists", "link", "Weekly shop"),
            ("profile", "/user/profile/edit", "textbox", "Full Name"),
            ("profile", "/user/profile/edit", "button", "Update"),
        )),
)}

# Used only for set C: elements matched across releases, with no workflows run on them.
ELEMENT_ONLY = {a.name: a for a in (
    App("ghost", "ghost", 2368, "/var/lib/ghost/content", "data/ghost.db", ("amber@example.test", "amber-local-only1"),
        "/ghost/#/signin", "5.59.0", ("5.105.0",), ("5.105.0",),
        ("/ghost/#/dashboard", "/ghost/#/posts", "/ghost/#/pages", "/ghost/#/tags", "/ghost/#/tags/new",
         "/ghost/#/members", "/ghost/#/members/new", "/ghost/#/settings", "/ghost/#/settings/general",
         "/ghost/#/settings/design", "/ghost/#/settings/navigation", "/ghost/#/settings/staff", "/ghost/#/editor/post"),
        _seed_ghost, single_page=True, fresh=True,
        env={"NODE_ENV": "development", "url": "{url}", "security__staffDeviceVerification": "false", "database__client": "sqlite3",
             "database__connection__filename": "/var/lib/ghost/content/data/ghost.db"}),
    App("nextcloud", "nextcloud", 80, "/var/www/html", "data/owncloud.db", ("amber", "amber-local-only1"),
        "/login", "27-apache", ("29-apache",), ("29-apache",),
        ("/apps/dashboard/", "/apps/files/", "/apps/photos/", "/apps/activity/", "/settings/user",
         "/settings/user/security", "/settings/user/notifications", "/settings/user/theming",
         "/settings/admin/overview", "/settings/admin", "/settings/admin/sharing", "/settings/users"),
        _seed_nothing, fresh=True, memory="1g",
        env={"SQLITE_DATABASE": "nextcloud", "NEXTCLOUD_ADMIN_USER": "amber",
             "NEXTCLOUD_ADMIN_PASSWORD": "amber-local-only1", "NEXTCLOUD_TRUSTED_DOMAINS": "127.0.0.1"}),
    App("keycloak", "quay.io/keycloak/keycloak", 8080, "/opt/keycloak/data", "h2/keycloakdb.mv.db",
        ("amber", "amber-local-only"), "/admin/master/console/", "22.0.5", ("26.0.5",), ("26.0.5",),
        tuple(f"/admin/master/console/#/master/{p}" for p in (
            "clients", "clients/add-client", "client-scopes", "roles", "roles/new", "users", "users/add-user",
            "groups", "sessions", "events", "realm-settings", "realm-settings/login", "realm-settings/email",
            "authentication", "identity-providers", "user-federation")),
        _seed_nothing, owner=1000, single_page=True, fresh=True, command=("start-dev",), memory="1500m",
        env={"KEYCLOAK_ADMIN": "amber", "KEYCLOAK_ADMIN_PASSWORD": "amber-local-only"}),
)}
ALL_APPS = {**APPS, **ELEMENT_ONLY}
