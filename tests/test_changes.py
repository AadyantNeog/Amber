"""Every kind of change on a small page: it must alter the control, keep it working and stay hidden."""
import pytest

from amber.dom import candidates
from amber.session import open_session
from bench.changes import KINDS, NO_ANSWER, Applied, Case

PAGE = """<main><h1>Tasks</h1><form onsubmit="return false">
  <button type="button" id="save" onclick="done.textContent = 'saved'">Save</button>
  <button type="button" onclick="done.textContent = 'cancelled'">Cancel</button></form>
  <p id="done">nothing</p></main>"""


def case(kind, variant):
    return Case("c", "site", "t", "s", kind, variant, "^/?$", {"tag": "button", "role": "button", "name": "Save"},
                "Save", "button", None if kind in NO_ANSWER else "" if kind == "icon" else "Update", None,
                "Save as draft" if kind == "lookalike" else None, False)


@pytest.mark.parametrize("variant", (0, 1, 2))
@pytest.mark.parametrize("kind", KINDS)
def test_change(browser, site, kind, variant):
    if variant == 2 and kind != "remove":
        pytest.skip("only removal has a third variant")
    site.pages["/"] = PAGE
    applied = Applied(case(kind, variant))
    with open_session(browser, site.url, init_script=applied.script) as s:
        s.page.goto("/")
        s.settle()
        assert applied.in_place(s)
        found, handles = candidates(s.page)
        right = [i for i, h in enumerate(handles) if applied.is_answer(s, h)]
        assert "_" + "0" not in s.page.content() and applied._probe not in s.page.content()
        names = [c["name"] for c in found]
        if kind in NO_ANSWER:
            assert right == [] and "Save" not in names
            return
        assert len(right) == 1
        assert ("Save" in names) == (kind == "reuse")
        handles[right[0]].click()
        assert s.page.locator("#done").inner_text() == "saved"


def test_a_twin_link_drawn_later_is_hidden_too(browser, site):
    site.pages["/"] = '<main><a href="/x">Save</a></main>'
    gone = Case("c", "site", "t", "s", "remove", 0, "^/?$", {"tag": "a", "role": "link", "name": "Save"}, "Save", "link", None, None, None, False)
    applied = Applied(gone)
    with open_session(browser, site.url, init_script=applied.script) as s:
        s.page.goto("/")
        s.page.evaluate("document.querySelector('main').insertAdjacentHTML('beforeend', '<a href=\"/x\">Save</a>')")
        s.settle()
        assert applied.in_place(s) and candidates(s.page)[0] == []


def test_a_stopped_change_leaves_the_next_one_alone(browser, site):
    """Training applies thousands of changes to one page, one after another."""
    site.pages["/"] = PAGE
    with open_session(browser, site.url) as s:
        s.page.goto("/")
        s.page.evaluate("() => { window.__was = document.body.cloneNode(true); }")
        for kind, names in (("remove", ["Cancel"]), ("reword", ["Update", "Cancel"]), ("lookalike", ["Save as draft", "Update", "Cancel"])):
            applied = Applied(case(kind, 0))
            s.page.evaluate(applied.script)
            s.page.evaluate("document.dispatchEvent(new Event('DOMContentLoaded'))")
            assert [c["name"] for c in candidates(s.page)[0]] == names
            s.page.evaluate("(p) => window[p](undefined)", applied._probe)
            s.page.evaluate("() => { document.body.replaceWith(window.__was.cloneNode(true)); }")


def test_change_is_reapplied_after_a_redraw(browser, site):
    site.pages["/"] = PAGE
    applied = Applied(case("reword", 0))
    with open_session(browser, site.url, init_script=applied.script) as s:
        s.page.goto("/")
        s.page.evaluate("document.querySelector('main').innerHTML = document.querySelector('main').innerHTML.replace('Update', 'Save')")
        s.settle()
        found, handles = candidates(s.page)
        assert [c["name"] for c in found] == ["Update", "Cancel"]
        assert applied.is_answer(s, handles[0]) and not applied.is_answer(s, handles[1])
