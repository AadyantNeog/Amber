"""Amber's parts on tiny local pages. No Docker."""
import pytest

from amber.check import data_problem, pre_check, step_problem
from amber.compile import compile_recording, expected_text
from amber.dom import best_locator, candidates, changes_data, locate, url_shape
from amber.propose import Proposal, Rules
from amber.record import Recorder
from amber.repair import Repairer
from amber.replay import run
from amber.session import open_session
from amber.workflow import Step, Workflow, fingerprint, load

TOKEN = "a" * 64
HOME = '<h1>Tasks</h1><a href="/save">Save</a> <a href="/drop">Drop</a>'


def workflow_for(browser, site, name="Save", **step):
    """A one-click workflow recorded from the site as it is now."""
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        found, _ = candidates(s.page)
    el = next(c for c in found if c["name"] == name)
    target = {"locator": best_locator(el, found), "fingerprint": fingerprint(el)}
    return Workflow("w", "site", {}, [Step("open", "goto", "/"), Step("go", "click", target=target, **step)])


class Pick:
    name = "scripted"

    def __init__(self, wanted):
        self.wanted = wanted

    def propose(self, step, found, picture=None):
        return Proposal(next((i for i, c in enumerate(found) if c["name"] == self.wanted), None), 1.0, self.name)


def test_url_shape_hides_ids_and_tokens():
    assert url_shape(f"http://h:1/task/12/start/{TOKEN}?b=2&a=x") == "/task/{n}/start/{token}?a=x&b={n}"
    assert url_shape("/?csrf_token=short") == "/?csrf_token={token}"


def test_get_with_a_token_counts_as_changing_data():
    assert changes_data("GET", f"http://h/?action=close&csrf_token={TOKEN}")
    assert changes_data("POST", "http://h/x")
    assert changes_data("GET", f"http://h/task/1/start/{TOKEN}")
    assert not changes_data("GET", "http://h/task/1")
    assert not changes_data("GET", f"http://h/commit/{'a' * 40}")
    assert not changes_data("GET", f"http://h/avatars/{TOKEN}", "image")


def test_expected_text_prefers_inputs_and_skips_numbers():
    got = expected_text(["Menu"], ["Menu", "Pay", "Extra", "Closed: yes", "Created 12/24"], {"t": "Pay"})
    assert got == ["Pay", "Closed: yes", "Extra"]
    assert expected_text([], ["SAVE", "Edit task"], {}, ["Save"]) == ["Edit task"]


@pytest.mark.parametrize("html, why", [
    ("<h1>Tasks</h1>", "matches nothing"),
    ('<a href="/save">Save</a><a href="/save">Save</a>', "matches 2"),
    ('<a href="/drop">Save</a><a href="/save">Drop</a>', "link now goes to /drop"),
    ('<button>Save</button>', "matches nothing"),
], ids=["gone", "ambiguous", "labels swapped", "now a button"])
def test_replay_notices_a_changed_target(browser, site, html, why):
    site.pages.update({"/": HOME, "/save": "ok", "/drop": "ok"})
    wf = workflow_for(browser, site)
    site.pages["/"] = html
    with open_session(browser, site.url) as s:
        result = run(wf, s)
        assert (result.status, result.failed_step) == ("stopped", "go")
        assert why in result.reason
        assert s.page.url == site.url + "/", "it must stop before clicking"


def test_css_locator_landing_on_another_control_is_noticed(browser, site):
    site.pages["/"] = "<button>Save</button><button>Save</button>"
    wf = workflow_for(browser, site)
    assert "css" in wf.steps[1].target["locator"]
    site.pages["/"] = "<button>Delete</button><button>Save</button>"
    with open_session(browser, site.url) as s:
        assert "now named 'Delete'" in run(wf, s).reason


def test_id_and_name_attributes_come_before_a_css_path(browser, site):
    site.pages["/"] = '<input id="due"><input id="input-12" name="cost"><input id="input-13">'
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        found = candidates(s.page)[0]
        assert [best_locator(c, found)["css"][:18] for c in found] == ['[id="due"]', 'input[name="cost"]', found[2]["css"][:18]]
        assert all(locate(s.page, best_locator(c, found)).count() == 1 for c in found)


def test_missing_result_stops_the_run(browser, site):
    site.pages.update({"/": HOME, "/save": "something else"})
    wf = workflow_for(browser, site, expect_text=["Saved"])
    with open_session(browser, site.url) as s:
        assert "only 0 of 1 signs" in run(wf, s).reason


def test_unexpected_data_change_stops_the_run(browser, site):
    site.pages.update({"/": f'<a href="/save?csrf_token={TOKEN}">Save</a>', "/save": "Saved"})
    wf = workflow_for(browser, site, expect_text=["Saved"])
    with open_session(browser, site.url) as s:
        assert "sent one the step does not allow" in run(wf, s).reason


def test_other_hosts_are_blocked(browser, site):
    site.pages["/"] = '<img src="http://example.com/x.png">hi'
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        assert s.blocked == ["http://example.com/x.png"]


@pytest.mark.parametrize("html, name, why", [
    ('<a href="/remove">Store</a>', "Store", "riskier"),
    ('<a href="/save">Delete</a>', "Delete", "riskier"),
    ('<a href="http://example.com/save">Store</a>', "Store", "leave the app"),
    ("<button disabled>Store</button>", "Store", "disabled"),
    ('<input aria-label="Store">', "Store", "field"),
    ('<a href="/save">Store</a>', "Store", ""),
])
def test_pre_check(browser, site, html, name, why):
    site.pages["/"] = HOME
    step = workflow_for(browser, site).steps[1]
    site.pages["/"] = html
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        chosen = next(c for c in candidates(s.page)[0] if c["name"] == name)
    problem = pre_check(step, chosen, 1)
    assert why in problem if why else problem == ""


def test_risky_repair_needs_a_person(browser, site):
    site.pages.update({"/": HOME, "/save": "Saved"})
    wf = workflow_for(browser, site, expect_text=["Saved"], risk="risky")
    site.pages["/"] = '<a href="/save">Store</a>'

    def attempt(approve):
        with open_session(browser, site.url) as s:
            repairer = Repairer(Pick("Store"), copy=lambda: open_session(browser, site.url), approve=approve)
            return run(wf, s, repairer=repairer)

    assert attempt(None).decision.rejected_by == "human"
    assert attempt(lambda *_: False).saved is None
    assert attempt(lambda *_: True).saved.version == 2


def test_rules_can_say_none():
    step = Step("s", "click", target={"locator": {}, "fingerprint": {"tag": "a", "name": "Save", "id": "save"}})
    blank = dict.fromkeys(("id", "name_attr", "test_id", "neighbours", "role", "type", "cls", "href",
                           "title", "placeholder", "heading", "css"), "")
    assert Rules().propose(step, [{**blank, "tag": "input", "name": "zzz"}]).index is None
    assert Rules().propose(step, []).index is None


def test_records_typing_and_swaps_in_placeholders(browser, site):
    site.pages.update({
        "/": '<form action="/done"><label>Title <input name="t"></label><button>Add</button></form>',
        "/done": "Added Milk"})
    with open_session(browser, site.url) as s:
        r = Recorder(s, "/")
        s.page.get_by_label("Title").fill("Milk")
        s.page.get_by_role("button", name="Add").click()
        s.page.wait_for_url("**/done*")
        wf = compile_recording(r.finish(), "w", "site", {"title": "Milk"})
    assert [(x.action, x.value) for x in wf.steps] == [("goto", "/"), ("fill", "${title}"), ("click", None)]
    assert wf.steps[2].expect_text == ["${title}", "Added ${title}"]


def test_label_click_is_recorded_once_with_the_page_before_it(browser, site):
    site.pages["/"] = """<button onclick="b.hidden = false">Open</button>
        <div id="b" hidden><label>Milk <input type="checkbox" onclick="d.textContent = 'One checked'"></label><p id="d"></p></div>"""
    with open_session(browser, site.url) as s:
        r = Recorder(s, "/")
        s.page.get_by_role("button", name="Open").click()
        s.page.get_by_text("Milk").click()
        steps = compile_recording(r.finish(), "w", "site", {}).steps
    assert [x.action for x in steps] == ["goto", "click", "click"]
    assert steps[2].target["locator"] == {"role": "checkbox", "name": "Milk"}
    assert steps[1].expect_text == [] and steps[2].expect_text == ["One checked"]
    with open_session(browser, site.url) as s:
        assert run(Workflow("w", "site", {}, steps), s).status == "completed"


def test_select_is_recorded_and_replayed(browser, site):
    site.pages["/"] = """<select aria-label="Priority" onchange="d.textContent = 'Set to ' + value"><option>Low<option>High</select><p id="d"></p>"""
    with open_session(browser, site.url) as s:
        r = Recorder(s, "/")
        s.page.get_by_label("Priority").select_option("High")
        steps = compile_recording(r.finish(), "w", "site", {}).steps
    assert (steps[1].action, steps[1].value, steps[1].expect_text) == ("select", "High", ["Set to High"])
    with open_session(browser, site.url) as s:
        assert run(Workflow("w", "site", {}, steps), s).status == "completed"


def test_refuses_to_record_a_password(browser, site):
    site.pages["/"] = '<input type="password"><button>Go</button>'
    with open_session(browser, site.url) as s:
        r = Recorder(s, "/")
        s.page.fill("input", "hunter2")
        s.page.click("button")
        assert "hunter2" not in str(r.events)
        with pytest.raises(ValueError, match="password"):
            r.finish()


def test_names_ignore_styling_and_match_playwright(browser, site):
    site.pages["/"] = """<style>button{text-transform:uppercase}</style>
        <button><i aria-hidden="true">x</i> Mark <b>done</b></button> <button>Undo<span hidden>secret</span></button>
        <button><img alt="Pin"></button> <label>Title <input></label> <button title="More"></button>"""
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        found = candidates(s.page)[0]
        assert [c["name"] for c in found] == ["Mark done", "Undo", "Pin", "Title", "More"]
        for c in found:
            assert locate(s.page, best_locator(c, found)).count() == 1


def test_versions_are_kept(tmp_path):
    first = Workflow("w", "a", {"t": "Pay"}, [Step("s", "click", target={"locator": {"css": "a"}, "fingerprint": {}})])
    first.save(tmp_path)
    second = first.repaired(0, {"locator": {"role": "link", "name": "Rent"}, "fingerprint": {}},
                            {"proposer": "rules"}, {"t": "Rent"})
    second.save(tmp_path)
    now = load(tmp_path / "w.yaml")
    assert now.version == 2 and now.steps[0].target["locator"]["name"] == "${t}"
    assert load(tmp_path / "history" / "w.v1.yaml") == first
    with pytest.raises(ValueError, match="already at version 2"):
        second.save(tmp_path)


def step_with(**more):
    return Step("s", "click", target={"locator": {}, "fingerprint": {}}, **more)


@pytest.mark.parametrize("sent, why", [
    (["POST /labels/delete"], ""),
    (["POST /labels/delete?id={n}"], ""),  # a newer version added something to the address
    (["POST /labels/delete", "POST /-/fetch-redirect"], ""),  # harmless extra
    (["POST /labels/delete", "POST /repo/remove"], "does not allow"),
    (["POST /labels/save"], "was not sent"),
    ([], "was not sent"),
])
def test_a_saving_step_must_send_its_request(sent, why):
    step = step_with(allow_requests=["POST /labels/delete"], must_send=["POST /labels/delete"], risk="write")
    problem = data_problem(step, sent)
    assert why in problem if why else problem == ""


def test_a_reading_step_may_not_save():
    assert "does not allow" in data_problem(step_with(), ["POST /anything"])
    assert data_problem(step_with(), ["POST /renew?x={n}"], ["POST /renew"]) == ""


def test_the_users_own_item_must_be_there():
    step = step_with(expect_text=["Order firewood", "No due date set.", "Details"], expect_url="/issues/{n}")
    wrong = ["Paint the fence #3", "No due date set.", "Details"]
    assert "'Order firewood'" in step_problem(step, "/issues/{n}", wrong, [], [], inputs={"t": "Order firewood"}, repaired=True)
    assert step_problem(step, "/issues/{n}", ["Order firewood #2", *wrong], [], [], inputs={"t": "Order firewood"}, repaired=True) == ""


def test_a_repaired_step_needs_more_evidence_than_others():
    step = step_with(expect_text=["Label", "Milestone", "Project", "Author"], expect_url="/issues")
    shown = ["Label", "Milestone"]  # 2 of 6: the address counts twice and is wrong
    assert "only 2 of 6" in step_problem(step, "/pulls", shown, [], [], repaired=True, came_from="/")
    assert step_problem(step, "/pulls", shown, [], [], came_from="/") == ""
    assert "only 0 of 6" in step_problem(step, "/elsewhere", [], [], [], came_from="/")


def test_reworded_text_still_counts_as_evidence():
    step = step_with(expect_text=["The label has been deleted."])
    assert step_problem(step, "/", ["The label has now been deleted."], [], [], repaired=True) == ""
    assert step_problem(step, "/", ["The issue has been closed."], [], [], repaired=True) != ""
