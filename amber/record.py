"""Record what happens in a browser, whoever is driving it.

A listener inside the page reports each click and field edit before the page reacts. It works the
same for a person, a Playwright script or a browser agent attached to the same browser.
"""
from __future__ import annotations

from .dom import HELPERS, candidates, changes_data, locators, text_lines, url_shape
from .session import Session

_LISTENER = """
(() => {
  if (window.top !== window) return;
  const h = (HELPERS)();
  const FIELD = 'input:not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]),textarea,select';
  const send = (kind, el, value) => {
    const brief = (o) => ({tag: o.tagName.toLowerCase(), role: h.role(o), name: h.name(o).slice(0, 120), id: o.id || '',
      name_attr: o.getAttribute('name') || '', test_id: o.getAttribute('data-testid') || ''});
    // Clicking a label reacts first and clicks its checkbox second, and a field reports a change only
    // after the typing. So the page before the action is taken when the mouse goes down or the
    // field gets the focus.
    const before = (kind === 'click' ? pressed : focused) || {t: Date.now(), lines: h.lines()};
    pressed = focused = null;
    window.__amberRecord({
      kind, value, t: before.t, url: location.href, lines: before.lines, element: h.describe(el),
      others: h.elements().map(brief),
    });
  };
  let pressed = null, focused = null, clicked = null;
  document.addEventListener('focusin', (e) => {
    if (e.target.matches?.(FIELD)) focused = {t: Date.now(), lines: h.lines()};
  }, true);
  document.addEventListener('pointerdown', () => { pressed = {t: Date.now(), lines: h.lines()}; }, true);
  document.addEventListener('click', (e) => {
    const el = h.owner(e.target);
    // A label click is usually followed by a second click on its checkbox, made by the browser.
    if (!el || el.matches(FIELD) || (el === clicked?.el && Date.now() - clicked.t < 100)) return;
    clicked = {el, t: Date.now()};
    send('click', el, null);
  }, true);
  document.addEventListener('change', (e) => {
    if (!e.target.matches(FIELD)) return;
    if (e.target.type === 'password') send('secret', e.target, null);
    else if (e.target.tagName === 'SELECT') send('select', e.target, e.target.selectedOptions[0]?.label ?? '');
    else send('fill', e.target, e.target.value);
  }, true);
})();
""".replace("HELPERS", HELPERS)


class Recorder:
    def __init__(self, session: Session, start_path: str):
        self.session = session
        self.start_path = start_path
        self.events: list[dict] = []
        page = session.page
        page.expose_binding("__amberRecord", lambda _source, event: self.events.append(event))
        page.add_init_script(_LISTENER)
        page.goto(start_path)

    def finish(self) -> dict:
        """The recording as plain data. Call once the last action has taken effect."""
        if any(e["kind"] == "secret" for e in self.events):
            raise ValueError("a password was typed; log in before recording, not during it")
        page = self.session.page
        end = {"url": page.url, "lines": text_lines(page), "others": candidates(page)[0]}
        steps = []
        for i, event in enumerate(self.events):
            after = self.events[i + 1] if i + 1 < len(self.events) else end
            until = after.get("t", float("inf"))
            sent = [r for r in self.session.requests
                    if event["t"] <= r["request"].timing["startTime"] < until]
            steps.append({
                "kind": event["kind"], "value": event["value"], "element": event["element"],
                "locators": locators(event["element"], event["others"]),
                "url_after": url_shape(after["url"]),
                "lines_before": event["lines"], "lines_after": after["lines"],
                "controls_after": sorted({o["name"] for o in after["others"] if o["name"]}),
                "data_changes": [f"{r['method']} {url_shape(r['url'])}" for r in sent
                                 if changes_data(r["method"], r["url"], r["kind"])],
                # The ones that do the saving: anything but a GET, or a GET that opened a page. A token on
                # a background GET is usually just how the page fetches one of its parts.
                "saves": [f"{r['method']} {url_shape(r['url'])}" for r in sent
                          if changes_data(r["method"], r["url"], r["kind"]) and (r["method"] != "GET" or r["kind"] == "document")],
            })
        return {"start": self.start_path, "steps": steps}
