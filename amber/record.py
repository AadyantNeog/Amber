"""Record what happens in a browser, whoever is driving it.

A listener inside the page reports each click and field edit before the page reacts. It works the
same for a person, a Playwright script or a browser agent attached to the same browser.
"""
from __future__ import annotations

from .dom import HELPERS, changes_data, text_lines, url_shape
from .session import Session

_LISTENER = """
(() => {
  if (window.top !== window) return;
  const h = (HELPERS)();
  const FIELD = 'input:not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]),textarea,select';
  const send = (kind, el, value) => {
    const all = h.elements(), me = h.describe(el);
    const same = (key) => all.filter((o) => key(o)).length;
    window.__amberRecord({
      kind, value, t: Date.now(), url: location.href, lines: h.lines(), element: me,
      same_name: same((o) => h.role(o) === me.role && h.name(o) === me.name),
      same_test_id: me.test_id ? same((o) => o.getAttribute('data-testid') === me.test_id) : 0,
    });
  };
  document.addEventListener('click', (e) => {
    const el = h.owner(e.target);
    if (el && !el.matches(FIELD)) send('click', el, null);
  }, true);
  document.addEventListener('change', (e) => {
    if (!e.target.matches(FIELD)) return;
    const secret = e.target.type === 'password';
    send(secret ? 'secret' : 'fill', e.target, secret ? null : e.target.value);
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
        end = {"url": page.url, "lines": text_lines(page)}
        steps = []
        for i, event in enumerate(self.events):
            after = self.events[i + 1] if i + 1 < len(self.events) else end
            until = after.get("t", float("inf"))
            sent = [r for r in self.session.requests
                    if event["t"] <= r["request"].timing["startTime"] < until]
            steps.append({
                "kind": event["kind"], "value": event["value"], "element": event["element"],
                "same_name": event["same_name"], "same_test_id": event["same_test_id"],
                "url_after": url_shape(after["url"]),
                "lines_before": event["lines"], "lines_after": after["lines"],
                "data_changes": [f"{r['method']} {url_shape(r['url'])}" for r in sent
                                 if changes_data(r["method"], r["url"])],
            })
        return {"start": self.start_path, "steps": steps}
