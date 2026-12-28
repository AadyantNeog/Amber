"""The app engine on a small practice site that misbehaves the way real ones did. No Docker, no internet."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from app import collect, work
from app.browser import visit
from app.collect import Collect
from app.engine import run
from app.rules import Rules, parse
from app.store import Store
from app.task import everything, read, save, undo
from app.teach import Talk, Teacher, lesson, make, prove

JOBS = ["Research Intern", "Data Engineer", "Machine Learning Internship", "Office Manager", "Internal Auditor", "Robotics Intern"]
EASY = Rules(pause=0)


class Shop:
    """What the practice site looks like now. Tests change it to play a redesign."""

    def __init__(self):
        self.jobs, self.posts = list(JOBS), []
        self.menu, self.menu_to, self.jobs_label = "Careers", "/careers", "Open jobs"
        self.search, self.moved, self.missing, self.count = True, False, False, 3
        self.extra = self.extra_script = ""
        self.per_page = 100

    def home(self):
        link = f'<a href="{self.menu_to}">{self.menu}</a>' if self.menu else "<span>Careers are closed</span>"
        return f"<h1>Acme</h1><nav><a href='/about'>About us</a> {link} <a href='/news'>News</a></nav>{self.extra}"

    def careers(self):
        return f"<h1>Work here</h1><a href='/careers/jobs'>{self.jobs_label}</a> <a href='/careers/life'>Life at Acme</a>"

    def list(self, q, page=1):
        shown = [(i, j) for i, j in enumerate(self.jobs) if q.lower() in j.lower()]
        more = f"<a href='/careers/jobs?page={page + 1}'>Next</a>" if len(shown) > page * self.per_page else ""
        shown = shown[(page - 1) * self.per_page:page * self.per_page]
        rows = "".join(f"<li class='job'><a class='title' href='/job/{i}'>{j}</a><p class='place'>Pune</p></li>" for i, j in shown)
        # The address and the list follow the typing after a delay, as on real job boards.
        return f"""<h1>Jobs</h1><label>Search <input id="q" value="{q}"></label>
          <label>Type <select id="t"><option>All</option><option>Contract ({self.count})</option></select></label>
          <button id="star" aria-label="Follow">Follow</button><ul class="jobs">{rows}</ul>{more}<a href="/about">About us</a>
          <script>let t; q.oninput = () => {{ clearTimeout(t); t = setTimeout(() => {{ location.href = '/careers/jobs?q=' + encodeURIComponent(q.value); }}, 700); }};
          star.onclick = () => fetch('/follow', {{method: 'POST'}});
          document.getElementById('t').onchange = (e) => {{ history.pushState({{}}, '', '/careers/jobs?type=' + e.target.selectedIndex); }};</script>"""


@pytest.fixture
def shop():
    s = Shop()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlsplit(self.path)
            q, page = parse_qs(u.query).get("q", [""])[0], int(parse_qs(u.query).get("page", ["1"])[0])
            pages = {"/": s.home, "/careers": s.careers, "/careers/jobs": lambda: s.list(q, page), "/work": s.careers,
                     "/find": lambda: f"<h1>Find</h1><form action='/careers/jobs'><input name='q' aria-label='Find a job'></form>"}
            body = None if s.missing and u.path == "/careers/jobs" else pages.get(u.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            # Every page tells a tracker that it was opened, which must not count as a change.
            self.wfile.write(((body() if body else "<h1>Page not found</h1>") + f"<script>navigator.sendBeacon('/track', 'x'); {s.extra_script}</script>").encode())

        def do_POST(self):
            s.posts.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield s
    server.shutdown()


def taught(browser, shop, start="/", do=(), example=".title", **more):
    with visit(browser, shop.url, EASY) as v:
        t = Teacher(v, start)
        for step in do:
            step(v.page)
            v.page.wait_for_timeout(900)
            v.settle()
        task, items = make(t, t.finish(), v.page.query_selector(example), "jobs", **more)
    prove(browser, task, items, EASY)
    return task


def click(name):
    return lambda page: page.get_by_role("link", name=name).click()


BROWSE = (click("Careers"), click("Open jobs"))
titles = lambda report: [i["title"] for i in report.items]


def test_repeats_a_task_and_collects_the_list(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    r = run(browser, task, rules=EASY)
    assert (r.status, titles(r)) == ("ok", JOBS)
    assert r.items[0] == {"title": "Research Intern", "link": f"{shop.url}/job/0", "file": "", "detail": "Pune"}
    assert task.collect.links == "/job/*"


def test_waits_for_a_slow_search_and_takes_another_value(browser, shop):
    """The mistake on a real job board: finishing before the search took effect, and calling it a success."""
    task = taught(browser, shop, "/careers/jobs", [lambda p: p.get_by_label("Search").fill("intern")], inputs={"search": "intern"})
    assert titles(run(browser, task, rules=EASY)) == [j for j in JOBS if "intern" in j.lower()]
    assert titles(run(browser, task, {"search": "data"}, rules=EASY)) == ["Data Engineer"]


def test_a_search_that_does_nothing_is_not_a_success(browser, shop):
    task = taught(browser, shop, "/careers/jobs", [lambda p: p.get_by_label("Search").fill("intern")], inputs={"search": "intern"})
    r = run(browser, task, rules=EASY, script="document.addEventListener('input', (e) => e.stopImmediatePropagation(), true)")
    assert r.status == "check" and "not /careers/jobs?q=intern" in r.note


def test_typing_that_is_never_left_is_still_one_step(browser, shop):
    task = taught(browser, shop, "/find", [lambda p: p.get_by_label("Find a job").press_sequentially("data", delay=40)], example="h1")
    assert [(s.action, s.value) for s in task.workflow.steps] == [("goto", "/find"), ("fill", "data")]


def test_enter_starts_the_search(browser, shop):
    def ask(page):
        page.get_by_label("Find a job").fill("engineer")
        page.keyboard.press("Enter")
    task = taught(browser, shop, "/find", [ask], inputs={"what": "engineer"})
    assert task.workflow.steps[-1].action == "search"
    assert titles(run(browser, task, {"what": "robotics"}, rules=EASY)) == ["Robotics Intern"]


def test_nothing_that_could_change_data_reaches_the_site(browser, shop):
    def follow(page):
        page.get_by_role("button", name="Follow").click()
    task = taught(browser, shop, do=(*BROWSE, follow))
    r = run(browser, task, rules=EASY)
    assert r.status == "ok" and r.blocked >= 2
    assert shop.posts == []


def test_two_renamed_controls_are_repaired_together(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    shop.menu, shop.jobs_label = "Careers at Acme", "See open jobs"
    r = run(browser, task, rules=EASY)
    assert (r.status, titles(r), len(r.patches)) == ("repaired", JOBS, 2)
    better = task.patched(r.patches, {}, "Amber")
    assert better.workflow.version == 2 and run(browser, better, rules=EASY).status == "ok"


def test_reaching_the_right_page_supports_earlier_repairs(browser, shop):
    """Opening a menu changes no address, so by itself nothing shows that the right menu was opened."""
    menu = lambda name, to: (f"<button onclick='m.hidden = !m.hidden'>{name}</button><div id='m' hidden><a href='/careers/jobs'>{to}</a></div>")
    shop.menu, shop.extra = "", menu("Filter by type", "Open jobs")
    press = lambda page: page.get_by_role("button", name="Filter by type").click()
    task = taught(browser, shop, do=(press, click("Open jobs")))
    shop.extra = menu("Job type", "See open jobs")
    r = run(browser, task, rules=EASY)
    assert (r.status, len(r.patches), titles(r)) == ("repaired", 2, JOBS), r.note


def test_a_missing_control_stops_the_run(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    shop.menu = ""
    r = run(browser, task, rules=EASY)
    assert r.status == "failed" and "Careers" in r.note and r.items == []


def test_a_missing_page_is_a_failure(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    shop.missing = True
    r = run(browser, task, rules=EASY)
    assert r.status == "failed" and "404" in r.note and r.items == []


def test_an_empty_list_is_not_a_success(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    shop.jobs = []
    r = run(browser, task, rules=EASY)
    assert r.status == "check" and "found nothing" in r.note


def test_a_list_that_loads_slowly_is_waited_for(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    late = """addEventListener('DOMContentLoaded', () => { const u = document.querySelector('ul.jobs'); if (!u) return;
      const all = u.innerHTML; u.innerHTML = ''; setTimeout(() => { u.innerHTML = all; }, 6000); })"""
    assert titles(run(browser, task, rules=EASY, script=late)) == JOBS


def test_a_changed_number_in_a_name_is_not_a_change(browser, shop):
    choose = lambda page: page.get_by_label("Type").select_option(index=1)
    task = taught(browser, shop, "/careers/jobs", [choose])
    shop.count = 12
    assert run(browser, task, rules=EASY).status == "ok"


def test_a_new_address_is_asked_about_once(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    shop.menu_to = "/work"
    r = run(browser, task, rules=EASY)
    assert r.status == "check" and "the address is /work, not /careers as before" in r.note
    assert titles(r) == JOBS
    better = task.patched(r.patches, {}, "you")
    assert run(browser, better, rules=EASY).status == "ok"


def test_only_new_items_are_new(browser, shop, tmp_path):
    task, store = taught(browser, shop, do=BROWSE), Store(tmp_path)
    _, new = store.add(run(browser, task, rules=EASY))
    assert len(new) == len(JOBS)
    shop.jobs.append("Chip Design Intern")
    _, new = store.add(run(browser, task, rules=EASY))
    assert [i["title"] for i in new] == ["Chip Design Intern"]


def test_a_doubtful_run_does_not_mark_items_as_seen(browser, shop, tmp_path):
    task, store = taught(browser, shop, do=BROWSE), Store(tmp_path)
    r = run(browser, task, rules=EASY)
    r.status = "check"
    store.add(r)
    assert len(store.add(r)[1]) == len(JOBS)
    store.answer(store.last("jobs"), "approved")
    assert store.add(r)[1] == []


def test_an_item_gets_its_own_link_not_its_authors(browser):
    """arXiv's layout. Taking the first link gave every paper its author's page, and papers by one author vanished."""
    page = browser.new_page()
    paper = lambda n, who: (f"<dt><a name='item{n}'>[{n}]</a> <a href='/abs/{n}'>arXiv:{n}</a></dt><dd><div class='meta'>"
                            f"<div class='list-title'><span>Title:</span> Paper {n}</div><div><a href='/by/{who}'>{who}</a></div></div></dd>")
    page.set_content("<base href='https://x.test/'><dl>" + "".join(paper(n, "Rao" if n < 3 else "Sen") for n in (1, 2, 3)) + "</dl>")
    items, _ = collect.read(page, collect.describe(page.query_selector(".list-title")))
    assert [(i["title"], i["link"]) for i in items] == [(f"Paper {n}", f"https://x.test/abs/{n}") for n in (1, 2, 3)]
    page.close()


# Stands in for a person: does the task, then points at the second result whenever Amber waits for a click.
PERSON = """addEventListener('load', () => {
  if (!window.__amberBar) return;  // only in the window where a person is teaching
  const go = (t) => [...document.querySelectorAll('a')].find((a) => a.textContent === t)?.click();
  if (location.pathname === '/') go('Careers');
  if (location.pathname === '/careers') go('Open jobs');
  const q = document.getElementById('q');
  if (q && !q.value) { q.focus(); q.value = 'intern'; q.dispatchEvent(new Event('input', {bubbles: true})); }
  setInterval(() => { if (window.__amberPicked === null) document.querySelectorAll('.title')[1].click(); }, 200);
});"""


class Answers(Talk):
    """Presses the right button at every stage, as the page would."""

    def __init__(self, details):
        super().__init__()
        self.details, self.stages = details, []

    def changed(self):
        self.stages.append(self.stage)
        if self.stage == "confirm":
            self.press("yes")
        elif self.stage == "details":
            self.offered = self.detail["may_change"]
            self.press("details", self.details)

    def wait(self, v, *wanted):
        if "done" in wanted:
            v.page.wait_for_url("**/careers/jobs?q=intern")
            v.settle()
            return "done", None
        return super().wait(v, *wanted)


def test_teaching_by_hand(browser, shop, tmp_path, monkeypatch):
    monkeypatch.setattr("app.teach.read_rules", lambda site: EASY)
    shop.extra_script = PERSON
    talk = Answers({"title": "Intern jobs", "inputs": {"what": "intern"}, "keep": [], "pages": 1})
    task = lesson(browser, "found", shop.url, talk, tmp_path)
    assert talk.stages == ["doing", "reading", "pointing", "confirm", "details", "proving"]
    assert talk.offered == [{"value": "intern", "what": "you typed “intern”", "name": "search"}]
    assert task.title == "${what} jobs" and shop.posts == []
    shop.extra_script = ""
    assert titles(run(browser, everything(tmp_path)["found"], {"what": "robot"}, rules=EASY)) == ["Robotics Intern"]


def test_reads_more_pages(browser, shop):
    shop.per_page = 2
    task = taught(browser, shop, do=BROWSE)
    task.collect.pages = 2
    assert titles(run(browser, task, rules=EASY)) == JOBS[:4]
    task.collect.pages = 9
    assert titles(run(browser, task, rules=EASY)) == JOBS


def test_words_to_keep_are_whole_words():
    items = [{"title": j, "link": "", "detail": ""} for j in JOBS]
    kept = [i["title"] for i in collect.kept(Collect({}, keep=["intern", "internship"]), items)]
    assert kept == ["Research Intern", "Machine Learning Internship", "Robotics Intern"]


def test_closed_pages_are_not_opened(browser, shop):
    task = taught(browser, shop, do=BROWSE)
    r = run(browser, task, rules=Rules(disallow=["/careers/jobs"], pause=0))
    assert r.status == "failed" and "asks automated visitors not to open" in r.note


def test_a_repair_must_mention_the_users_own_words(browser, shop):
    """The research version once accepted “Pay insurance” for “Pay invoice”."""
    shop.jobs = ["Pay invoice", "Pay insurance", "Book dentist"]
    with visit(browser, shop.url, EASY) as v:
        t = Teacher(v, "/careers/jobs")
        found = [e["title"] for e in collect.read(v.page, collect.describe(v.page.query_selector(".title")))[0]]
        assert found == shop.jobs
        from amber.dom import candidates, locators
        from amber.workflow import Step, fingerprint
        from app.engine import propose
        all_, _ = candidates(v.page)
        one = next(c for c in all_ if c["name"] == "Pay invoice")
        step = Step("s", "click", target={"locator": locators(one, all_)[0], "fingerprint": fingerprint(one)})
        v.page.evaluate("document.querySelector('.job').remove()")
        fix = propose(v, step, {"task": "Pay invoice"})
        assert fix.element is None


@pytest.mark.parametrize("text, path, allowed", [
    ("User-agent: *\nDisallow: /search", "/search?q=a", False),
    ("User-agent: *\nDisallow: /search", "/list/new", True),
    ("User-agent: *\nDisallow: /\nAllow: /list", "/list/cs.LG/new", True),
    ("User-agent: *\nDisallow: /*?*", "/jobs?q=intern", False),
    ("User-agent: *\nDisallow: /*.pdf$", "/a.pdf?x=1", True),
    ("User-agent: other\nDisallow: /", "/a", True),
    ("User-agent: other\nUser-agent: *\nDisallow: /a", "/a", False),
    ("", "/anything", True),
])
def test_site_rules(text, path, allowed):
    assert parse(text).allows("https://x.test" + path) is allowed


def test_a_site_can_ask_for_a_longer_pause():
    assert parse("User-agent: *\nCrawl-delay: 15").pause == 15
    assert parse("User-agent: *\nCrawl-delay: 0").pause == 2


def test_undo_goes_back_one_version(browser, shop, tmp_path):
    task = taught(browser, shop, do=BROWSE)
    save(task, tmp_path)
    save(task.patched([], {}, "you"), tmp_path)
    assert everything(tmp_path)["jobs"].workflow.version == 2
    assert undo("jobs", tmp_path) == 1
    assert read(tmp_path / "tasks" / "jobs.yaml") == task
