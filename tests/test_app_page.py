"""Amber's own page and the server behind it. No Docker, no internet."""
import json
import time
import urllib.error
import urllib.request
from datetime import datetime

import pytest

from app import files, web
from app.engine import Report
from app.rules import Rules
from app.task import Patch, everything, save
from tests.test_app import BROWSE, JOBS, PERSON, shop, taught  # noqa: F401 (shop is a fixture)

EASY = Rules(pause=0)


@pytest.fixture
def amber(tmp_path, monkeypatch):
    monkeypatch.setattr("app.engine.read_rules", lambda site: EASY)
    monkeypatch.setattr("app.teach.read_rules", lambda site: EASY)
    monkeypatch.setattr("app.task.EXAMPLES", tmp_path / "none")
    server, amber = web.start(tmp_path, port=0)
    amber.url, amber.unseen = f"http://127.0.0.1:{server.server_port}", True
    yield amber
    amber.stop.set()
    server.shutdown()


def ask(amber, path, body=None, **headers):
    request = urllib.request.Request(amber.url + path, None if body is None else json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def secret(amber):
    return ask(amber, "/")[1].decode().split('name="amber" content="')[1].split('"')[0]


def until(test, seconds=60):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.1)


def report(titles_, status="ok", **more):
    return Report("jobs", status, items=[{"title": t, "link": f"https://x.test/{t}", "file": "", "detail": ""} for t in titles_], **more)


def test_other_websites_cannot_give_orders(amber):
    key = secret(amber)
    assert ask(amber, "/api/state")[0] == 403
    assert ask(amber, "/api/run", {})[0] == 403
    assert ask(amber, "/api/run", {}, **{"X-Amber": "guess"})[0] == 403
    # A site can point its own name at this computer, and its page would then be allowed to read ours.
    assert ask(amber, "/", Host="evil.test")[0] == 403
    assert ask(amber, "/api/state", Host="evil.test", **{"X-Amber": key})[0] == 403
    assert ask(amber, "/api/state", **{"X-Amber": key})[0] == 200


@pytest.mark.parametrize("path", ["/pictures/../amber.db", "/pictures/..%2famber.db", "/files/%2e%2e/amber.db", "/../web.py", "/..%5cweb.py", "/pictures/C:/Windows/win.ini"])
def test_only_its_own_files_are_served(amber, path):
    assert ask(amber, path)[0] in (400, 403, 404)


def test_a_missed_daily_run_is_made_once(amber):
    at = lambda clock: datetime.fromisoformat(f"2027-01-05 {clock}")
    assert not amber.due(at("09:00"))
    amber.do("daily", {"at": "08:00"})
    assert not amber.due(at("07:59")) and amber.due(at("08:00")) and amber.due(at("21:30"))
    amber.store.set("daily done", "2027-01-05")
    assert not amber.due(at("21:30")) and amber.due(datetime.fromisoformat("2027-01-06 08:00"))
    with pytest.raises(web.Refused):
        amber.do("daily", {"at": "25:99"})


def test_what_is_new_until_it_is_read(amber, browser, shop):
    save(taught(browser, shop, do=BROWSE), amber.home)
    amber.store.add(report(["A", "B"]))
    assert [i["title"] for i in amber.state()["tasks"][0]["fresh"]] == ["A", "B"]
    amber.do("read", {})
    amber.store.add(report(["A", "B", "C"]))
    assert [i["title"] for i in amber.state()["tasks"][0]["fresh"]] == ["C"]
    amber.do("options", {"name": "jobs", "keep": ["b"]})
    assert amber.state()["tasks"][0]["fresh"] == [] and amber.task("jobs")["hidden"] == 2


def test_a_wrong_list_is_taken_back_with_its_repair(amber, browser, shop):
    task = taught(browser, shop, do=BROWSE)
    save(task, amber.home)
    fix = [Patch("“Careers” is now “News”", task.workflow.steps[1].id, "expect_url", "/news")]
    run, _ = amber.store.add(report(["Wrong"], "repaired", patches=fix))
    save(task.patched(fix, {}, "Amber"), amber.home)
    assert amber.do("wrong", {"run": run}) == {"undone": True}
    assert everything(amber.home)["jobs"].workflow.version == 1
    assert amber.task("jobs")["items"] == [] and amber.state()["record"]["wrong"] == 1
    assert len(amber.store.add(report(["Wrong"]))[1]) == 1  # it counts as new if a right run finds it


def test_only_the_newest_question_can_be_answered(amber, browser, shop):
    save(taught(browser, shop, do=BROWSE), amber.home)
    old, _ = amber.store.add(report(["A"], "check"))
    new, _ = amber.store.add(report(["A"], "check"))
    with pytest.raises(web.Refused):
        amber.do("approve", {"run": old})
    amber.do("approve", {"run": new})
    assert amber.state()["tasks"][0]["last"]["found"] == 1 and amber.task("jobs")["review"] is None
    with pytest.raises(ValueError):
        amber.do("approve", {"run": new})


def test_says_so_when_the_browser_is_missing(amber, browser, shop, monkeypatch):
    save(taught(browser, shop, do=BROWSE), amber.home)

    def broken(*_):
        raise RuntimeError("BrowserType.launch: Executable doesn't exist at chrome.exe")
    monkeypatch.setattr(web.work, "run_jobs", broken)
    amber.do("run", {})
    until(lambda: amber.trouble)
    assert "playwright install chromium" in amber.state()["trouble"] and not amber.running


def test_files_come_only_from_the_list(amber, browser, shop, monkeypatch):
    save(taught(browser, shop, do=BROWSE), amber.home)
    r = report(["Paper"])
    r.items[0]["file"] = shop.url + "/about"
    amber.store.add(r)
    monkeypatch.setattr(files, "read_rules", lambda site: EASY)
    with pytest.raises(web.Refused):
        amber.do("pdf", {"name": "jobs", "file": "http://127.0.0.1/other.pdf"})
    with pytest.raises((ValueError, OSError)):  # the page is not a PDF
        amber.do("pdf", {"name": "jobs", "file": r.items[0]["file"]})
    assert not list((amber.home / "files").rglob("*.pdf"))


def test_teach_run_and_read_from_the_page(amber, browser, shop):
    """The whole app through its page, with a script on the practice site standing in for the person."""
    shop.extra_script = PERSON
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(amber.url)
    page.get_by_role("link", name="Teach a task").click()
    page.get_by_label("Name").fill("Jobs at Acme")
    page.get_by_label("Page to start on").fill(shop.url)
    page.get_by_role("button", name="Open the window").click()
    until(lambda: shop.url and amber.lesson and amber.lesson["stage"] == "doing")
    page.wait_for_timeout(6000)  # the person does the task
    page.get_by_role("button", name="Done", exact=True).click()
    page.get_by_role("button", name="Yes, that is the list").click(timeout=30000)
    page.get_by_label("Show only items with one of these words").fill("research, robotics")
    page.get_by_role("button", name="Save the task").click()
    page.get_by_role("button", name="Run it now").click(timeout=60000)
    page.get_by_role("link", name="Robotics Intern").wait_for(timeout=60000)
    assert page.locator("#view .items .title").all_inner_texts() == ["Research Intern", "Robotics Intern"]

    shop.extra_script, shop.menu_to = "", "/work"  # the site moves a page, so Amber asks
    page.get_by_role("button", name="Run now").click()
    page.get_by_role("heading", name="Is this right?").wait_for(timeout=60000)
    assert "/work" in page.locator(".ask").inner_text()
    page.get_by_role("button", name="Yes, that is right").click()
    page.get_by_role("heading", name="Is this right?").wait_for(state="detached")
    page.get_by_role("button", name="Run now").click()
    until(lambda: len(amber.store.runs("jobs-at-acme")) == 3 and not amber.running)
    assert [r["status"] for r in amber.store.runs("jobs-at-acme")] == ["ok", "check", "ok"]
    assert errors == [] and shop.posts == []
    page.close()


def test_text_from_a_website_cannot_act_on_the_page(amber, browser, shop):
    save(taught(browser, shop, do=BROWSE), amber.home)
    r = report(["<img src=x onerror=document.title='owned'>"])
    r.items[0]["link"] = "javascript:document.title='owned'"
    amber.store.add(r)
    page = browser.new_page()
    page.goto(amber.url)
    page.get_by_text("<img src=x").first.wait_for()
    assert page.locator("#view .items img").count() == 0 and page.locator("#view .items a").count() == 0
    assert page.title() == "Amber"
    page.close()
