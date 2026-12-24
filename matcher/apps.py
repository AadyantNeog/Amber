"""The eight apps the matcher learns from. None is used for development or testing.

Redmine, linkding, Gotify, wallabag, Grafana, Node-RED, Memos and FreshRSS, each on an older and a
newer version (FreshRSS on one). All run in one container without a separate database server.
"""
from __future__ import annotations

import time
from base64 import b64encode
from urllib.parse import urlencode

from bench.apps.common import App, Instance, docker


def _nothing(inst: Instance) -> None:
    pass


def _redmine(inst: Instance) -> None:
    # Skip the forced password change, and load the default trackers, roles and statuses.
    docker("exec", inst.name, "bundle", "exec", "rails", "runner",
           "u=User.find_by_login('admin'); u.password='amber-local-only1'; u.must_change_passwd=false; u.save!(validate: false);"
           "Redmine::DefaultData::Loader.load('en') rescue nil;"
           "p1=Project.create!(name:'Household',identifier:'household',tracker_ids:Tracker.pluck(:id));"
           "%w[Boiler Fence Firewood].each{|t| Issue.create!(project:p1,subject:t,tracker:Tracker.first,author:u,status:IssueStatus.first,priority:IssuePriority.first)}")


def _linkding(inst: Instance) -> None:
    user, password = inst.app.login
    docker("exec", "-e", f"DJANGO_SUPERUSER_PASSWORD={password}", inst.name, "python", "manage.py",
           "createsuperuser", "--noinput", "--username", user, "--email", "amber@example.test")


def _gotify(inst: Instance) -> None:
    user, password = inst.app.login
    auth = {"Authorization": "Basic " + b64encode(f"{user}:{password}".encode()).decode()}
    for name in ("Doorbell", "Backup"):
        inst.call("POST", "/application", {"name": name, "description": "Local"}, **auth)
    inst.call("POST", "/client", {"name": "Phone"}, **auth)


def _memos(inst: Instance) -> None:
    user, password = inst.app.login
    who = {"username": user, "password": password}
    # Two versions, two ways to sign up; and both answer 503 for a moment after starting.
    for _ in range(40):
        for path, body in ((f"/api/v1/auth/signup?{urlencode(who)}", who), ("/api/v1/users", {"user": {**who, "role": "HOST"}, **who})):
            try:
                inst.call("POST", path, body)
                return
            except OSError:
                time.sleep(0.25)
    raise TimeoutError("Memos did not accept its first user")


def _freshrss(inst: Instance) -> None:
    user, password = inst.app.login
    run = ("cd /var/www/FreshRSS && ./cli/prepare.php >/dev/null; ./cli/do-install.php --default_user {u} --auth_type form "
           "--environment production --base_url http://localhost --language en --title FreshRSS --db-type sqlite; "
           "./cli/create-user.php --user {u} --password '{p}' --language en; chown -R www-data:www-data data")
    docker("exec", inst.name, "sh", "-c", run.format(u=user, p=password))


def _app(name, image, port, data, login, path, versions, seed, start, **more) -> App:
    return App(name, image, port, data, "", login, path, versions[0], versions[1:], versions[1:], start, seed, fresh=True, **more)


TRAIN = {a.name: a for a in (
    _app("redmine", "redmine", 3000, "/usr/src/redmine/files", ("admin", "amber-local-only1"), "/login",
         ("5.0.5", "6.0.1"), _redmine, ("/", "/projects/household", "/projects/household/issues", "/projects/household/issues/new",
                                        "/issues/1", "/admin", "/settings", "/users", "/my/account"), owner=999, memory="1g"),
    _app("linkding", "sissbruecker/linkding", 9090, "/etc/linkding/data", ("amber", "amber-local-only1"), "/login/",
         ("1.22.0", "1.36.0"), _linkding, ("/bookmarks", "/bookmarks/new", "/settings/general", "/settings/integrations")),
    _app("gotify", "gotify/server", 80, "/app/data", ("admin", "admin"), "/", ("2.2.0", "2.5.0"), _gotify,
         ("/#/", "/#/applications", "/#/clients", "/#/users", "/#/plugins"), single_page=True),
    _app("wallabag", "wallabag/wallabag", 80, "/var/www/wallabag/data", ("wallabag", "wallabag"), "/login",
         ("2.5.4", "2.6.9"), _nothing, ("/unread/list", "/config", "/tag/list", "/new", "/about", "/import/"), owner=65534,
         env={"SYMFONY__ENV__DOMAIN_NAME": "{url}"}),
    _app("grafana", "grafana/grafana-oss", 3000, "/var/lib/grafana", ("admin", "amber-local-only1"), "/login",
         ("9.5.21", "11.2.0"), _nothing, ("/", "/dashboards", "/datasources", "/plugins", "/admin/users", "/org/teams", "/org",
                                          "/profile", "/dashboard/new", "/alerting/list", "/admin/settings"), owner=472, single_page=True,
         env={"GF_SECURITY_ADMIN_PASSWORD": "amber-local-only1", "GF_ANALYTICS_REPORTING_ENABLED": "false"}),
    _app("nodered", "nodered/node-red", 1880, "/data", ("", ""), "/", ("3.1.0", "4.0.5"), _nothing, ("/",), owner=1000, single_page=True),
    _app("memos", "neosmemo/memos", 5230, "/var/opt/memos", ("amber", "amber-local-only1"), "/auth", ("0.22.4", "0.25.0"), _memos,
         ("/", "/explore", "/resources", "/archived", "/setting", "/inbox"), single_page=True),
    _app("freshrss", "freshrss/freshrss", 80, "/var/www/FreshRSS/data", ("amber", "amber-local-only1"), "/i/", ("1.21.0",), _freshrss,
         ("/i/", "/i/?c=subscription", "/i/?c=configure&a=display", "/i/?c=configure&a=reading", "/i/?c=configure&a=shortcut",
          "/i/?c=user&a=profile", "/i/?c=subscription&a=add", "/i/?c=stats")),
)}
