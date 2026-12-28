"""Learn a task from one demonstration: the steps, then one example of what to collect."""
from __future__ import annotations

import contextlib
import queue
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Browser, ElementHandle, Error

from amber.compile import compile_recording
from amber.dom import HELPERS, url_shape
from amber.record import _LISTENER, Recorder

from . import collect
from .browser import Visit, visit
from .collect import Collect
from .engine import run
from .rules import Rules, read as read_rules
from .task import Task, named, save

# Pressing Enter in a field is often what starts a search, and the research recorder does not note it.
_ENTER = """document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.matches?.('input')) window.__amberEnter(Date.now());
}, true);"""

# The research recorder notes a field when the person leaves it. A search that filters while they type may
# never be left, so typing is noted as it happens: once in full, then only the new value.
_TYPING = """(() => {
  if (window.top !== window) return;
  const h = (HELPERS)();
  let field = null, lines = [];
  document.addEventListener('focusin', () => { lines = h.lines(); }, true);
  document.addEventListener('input', (e) => {
    const el = e.target;
    if (!el.matches?.('input:not([type=checkbox]):not([type=radio]):not([type=password]),textarea')) return;
    if (field === el) return window.__amberRecord({kind: 'more', value: el.value, t: Date.now()});
    field = el;
    const brief = (o) => ({tag: o.tagName.toLowerCase(), role: h.role(o), name: h.name(o).slice(0, 120), id: o.id || '',
      name_attr: o.getAttribute('name') || '', test_id: o.getAttribute('data-testid') || ''});
    window.__amberRecord({kind: 'typed', value: el.value, t: Date.now(), url: location.href, lines, element: h.describe(el),
      others: h.elements().map(brief)});
  }, true);
})();""".replace("HELPERS", HELPERS)


def joined(events: list[dict]) -> list[dict]:
    """One `fill` for each field, however the typing was noticed."""
    out: list[dict] = []
    typing: dict | None = None
    for e in events:
        if e["kind"] == "typed":
            typing = {**e, "kind": "fill"}
            out.append(typing)
        elif e["kind"] == "more":
            if typing:
                typing["value"] = e["value"]
        elif e["kind"] == "fill" and typing and typing["element"]["css"] == e["element"]["css"]:
            typing["value"], typing = e["value"], None
        else:
            out.append(e)
            typing = None
    return out


# The next click points at an example. It is swallowed, so that pointing at a link does not open it.
_POINT = """() => {
  const events = ['pointerdown', 'mousedown', 'pointerup', 'mouseup'];
  const ours = (e) => e.target?.id === 'amber-bar';
  const stop = (e) => { if (ours(e)) return; e.preventDefault(); e.stopImmediatePropagation(); };
  const end = (e) => {
    if (ours(e)) return;
    stop(e);
    window.__amberStopPointing();
    let t = e.target;
    const same = (a, b) => a.innerText?.trim() === b?.innerText?.trim();
    while (/^(SPAN|B|EM|I|STRONG|MARK|SMALL)$/.test(t.tagName) && same(t, t.parentElement)) t = t.parentElement;
    window.__amberPicked = t;
  };
  window.__amberPicked = null;
  window.__amberStopPointing = () => {
    for (const k of events) window.removeEventListener(k, stop, true);
    window.removeEventListener('click', end, true);
  };
  for (const k of events) window.addEventListener(k, stop, true);
  window.addEventListener('click', end, true);
}"""

# A bar in the taught window that says what to do next. It lives in a closed shadow root, so neither the
# recorder nor the matcher can see it, and the site's own styles cannot reach it.
_BAR = """(() => {
  if (window.top !== window) return;
  let root = null, box = null;
  const css = (e, s) => { Object.assign(e.style, s); return e; };
  window.__amberShow = (state) => {
    if (!document.body) return;
    if (!root || !root.isConnected) {
      root = css(document.createElement('div'), {all: 'initial', position: 'fixed', left: '50%', bottom: '20px', transform: 'translateX(-50%)', zIndex: '2147483647'});
      root.id = 'amber-bar';
      box = root.attachShadow({mode: 'closed'}).appendChild(document.createElement('div'));
      document.documentElement.append(root);
    }
    box.replaceChildren();
    css(box, {display: 'flex', alignItems: 'center', gap: '14px', maxWidth: '760px', padding: '12px 14px 12px 20px', background: '#23180a',
      color: '#fff6e6', font: '500 16px/1.4 "Segoe UI", system-ui, sans-serif', borderRadius: '14px', boxShadow: '0 8px 30px #0006'});
    box.append(css(Object.assign(document.createElement('span'), {textContent: state.text}), {}));
    for (const [id, label] of state.buttons) {
      const b = css(Object.assign(document.createElement('button'), {textContent: label, type: 'button'}), {font: 'inherit', fontWeight: '600', color: '#23180a',
        background: '#ffb52e', border: '0', borderRadius: '9px', padding: '9px 16px', cursor: 'pointer', whiteSpace: 'nowrap'});
      b.addEventListener('click', () => window.__amberPress(id));
      box.append(b);
    }
  };
  const start = () => window.__amberBar().then((s) => s && window.__amberShow(s));
  document.readyState === 'loading' ? addEventListener('DOMContentLoaded', start) : start();
})();"""


class Teacher(Recorder):
    """The research recorder, opening the page politely and noting when Enter was pressed."""

    def __init__(self, v: Visit, path: str):
        self.session, self.start_path, self.events, self.enters = v, path, [], []
        v.page.expose_binding("__amberRecord", lambda _source, event: self.events.append(event))
        v.page.expose_binding("__amberEnter", lambda _source, at: self.enters.append(at))
        v.page.add_init_script(_LISTENER)
        v.page.add_init_script(_TYPING)
        v.page.add_init_script(_ENTER)
        v.goto(path)
        v.settle()
        self.opened_at = ""
        if why := v.problem():
            raise PermissionError(why)

    def finish(self) -> dict:
        page = self.session.page
        page.wait_for_timeout(1500)  # a search often waits for the typing to stop
        self.session.settle()
        if why := self.session.problem():
            raise ValueError(f"the page you ended on cannot be used: {why}")
        self.events = joined(self.events)
        # Where the first action was made. A quick person may have moved on before the first page was still.
        self.opened_at = url_shape(self.events[0]["url"] if self.events else page.url)
        out = super().finish()
        for i, (step, event) in enumerate(zip(out["steps"], self.events)):
            step["data_changes"] = step["saves"] = []  # none of them were let out
            until = self.events[i + 1]["t"] if i + 1 < len(self.events) else float("inf")
            if step["kind"] == "fill" and any(event["t"] <= t < until for t in self.enters):
                step["kind"] = "search"
        return out


def make(teacher: Teacher, recording: dict, example: ElementHandle, name: str, title: str = "",
         inputs: dict[str, str] | None = None, keep: list[str] | None = None) -> tuple[Task, list[dict]]:
    """The task, and the items it would collect from the page as it is now."""
    v, inputs = teacher.session, inputs or {}
    said = [recording["start"], *(s["value"] or "" for s in recording["steps"])]
    for k, value in inputs.items():
        if not any(value == s or value in re.split(r"[/?&=]", s) for s in said):
            raise ValueError(f"{k} is “{value}”, but that was never typed, chosen or part of the first address")
    item = collect.describe(example)
    items, _ = collect.read(v.page, item)
    if not items:
        raise ValueError("nothing could be collected from that example")
    flow = compile_recording(recording, name, urlsplit(v.site).netloc, inputs)
    opened = teacher.opened_at
    for k, value in inputs.items():
        opened = opened.replace(value, f"${{{k}}}")
    flow.steps[0].expect_url = opened
    # Text from the items themselves changes every day, so its absence would prove nothing.
    listed = " ".join(f"{i['title']} {i['detail']}" for i in items)
    for step in flow.steps:
        step.expect_text = [t for t in step.expect_text if t not in listed]
    links = "/".join(next((f"${{{k}}}" for k, value in inputs.items() if value == part), part) for part in collect.link_shape(items).split("/"))
    return Task(name, named(title or name.replace("-", " ").capitalize(), inputs), v.site, flow, Collect(item, links, len(items), keep or [])), items


def prove(browser: Browser, task: Task, items: list[dict], rules: Rules) -> None:
    """Repeat the task in a fresh browser. It is worth saving only if it finds the same things."""
    again = run(browser, task, rules=rules)
    if again.status != "ok":
        raise ValueError(f"it could not be repeated: {again.note}")
    wanted = {i["link"] or i["title"] for i in items}
    got = {i["link"] or i["title"] for i in again.items}
    if len(wanted & got) < 0.8 * len(wanted):
        raise ValueError(f"repeating it found other things: {len(wanted & got)} of {len(wanted)} items were the same")


def split(address: str) -> tuple[str, str]:
    u = urlsplit(address if "://" in address else f"https://{address}")
    return f"{u.scheme}://{u.netloc}", (u.path or "/") + (f"?{u.query}" if u.query else "")


class Stopped(Exception):
    """The person gave up on teaching."""


class Talk:
    """What teaching asks the person. Answers can come from the bar in the taught window or from `press`."""

    def __init__(self):
        self.pressed: queue.Queue = queue.Queue()
        self.bar: dict | None = None
        self.stage, self.detail = "opening", {}

    def press(self, what, with_=None) -> None:
        self.pressed.put((what, with_))

    def changed(self) -> None:
        """Called whenever there is something new to show."""

    def show(self, v: Visit | None, stage: str, text: str, buttons: list[tuple[str, str]] = (), **detail) -> None:
        self.stage, self.detail = stage, {"text": text, **detail}
        self.bar = {"text": text, "buttons": list(buttons)}
        while not self.pressed.empty():  # an answer to the question before is not an answer to this one
            if self.pressed.get()[0] == "stop":
                raise Stopped
        if v:
            with contextlib.suppress(Error):  # the page may be changing; the new one asks for the bar itself
                v.page.evaluate("(s) => window.__amberShow?.(s)", self.bar)
        self.changed()

    def wait(self, v: Visit, *wanted: str):
        """Keep the browser alive until one of the wanted answers comes."""
        while True:
            v.page.wait_for_timeout(100)
            while not self.pressed.empty():
                what, with_ = self.pressed.get()
                if what == "stop":
                    raise Stopped
                if what in wanted:
                    return what, with_

    def picked(self, v: Visit) -> ElementHandle:
        """The element the person clicks next."""
        v.page.evaluate(_POINT)
        while True:
            v.page.wait_for_timeout(100)
            if not self.pressed.empty() and self.pressed.get()[0] == "stop":
                raise Stopped
            if v.page.evaluate("() => !!window.__amberPicked"):
                return v.page.evaluate_handle("() => window.__amberPicked").as_element()


def may_change(recording: dict) -> list[dict]:
    """What was typed, and the parts of the first address: the things a person may want to vary."""
    out = []
    for s in recording["steps"]:
        if s["kind"] in ("fill", "search") and s["value"]:
            out.append({"value": s["value"], "what": f"you typed “{s['value']}”", "name": _short(s["element"]["name"]) or "search"})
    for part in recording["start"].split("?")[0].strip("/").split("/"):
        if re.fullmatch(r"[A-Za-z][\w.-]{2,}", part) and part not in ("jobs", "careers", "search", "list", "papers", "index.html"):
            out.append({"value": part, "what": f"“{part}” in the address", "name": ""})
    return list({o["value"]: o for o in reversed(out)}.values())[::-1]


def _short(text: str) -> str:
    return "_".join(re.findall(r"[a-z0-9]+", text.lower())[:2])


def lesson(browser: Browser, name: str, address: str, talk: Talk, home: Path | None = None) -> Task:
    """Teach one task. `browser` must be one the person can see."""
    site, path = split(address)
    rules = read_rules(site)
    if not rules.allows(site + path):
        raise PermissionError(f"{site} asks automated visitors not to open {path}")
    with visit(browser, site, rules) as v:
        v.page.expose_binding("__amberBar", lambda _source: talk.bar)
        v.page.expose_binding("__amberPress", lambda _source, what: talk.press(what))
        v.page.add_init_script(_BAR)
        teacher = Teacher(v, path)
        talk.show(v, "doing", "Do the task here. When you can see the results, press Done.", [("done", "Done")])
        talk.wait(v, "done")
        talk.show(v, "reading", "One moment…")
        recording = teacher.finish()
        while True:
            talk.show(v, "pointing", "Now click the title of one result.")
            example = talk.picked(v)
            try:
                _, items = make(teacher, recording, example, name)
            except ValueError as e:
                talk.show(v, "confirm", f"That did not work: {e}.", [("again", "Try another")], items=[], count=0)
                talk.wait(v, "again")
                continue
            titles = ", ".join(f"“{i['title'][:40]}”" for i in items[:2])
            talk.show(v, "confirm", f"Found {len(items)}: {titles}{' and more' if len(items) > 2 else ''}. Is that the whole list?",
                      [("yes", "Yes"), ("again", "No, pick again")], items=items[:8], count=len(items))
            if talk.wait(v, "yes", "again")[0] == "yes":
                break
        talk.show(v, "details", "Almost done. Answer the last questions in Amber.", may_change=may_change(recording))
        _, more = talk.wait(v, "details")
        task, items = make(teacher, recording, example, name, more.get("title", ""), more.get("inputs"), more.get("keep"))
        talk.show(v, "proving", "Repeating the task once, to be sure it works…")
    prove(browser, task, items, rules)
    task.collect.pages = max(1, min(int(more.get("pages") or 1), 10))
    save(task, home)
    return task


class Terminal(Talk):
    """Asks in the terminal. The bar in the window works too."""

    def changed(self) -> None:
        print(f"\n{self.detail['text']}")
        for i in self.detail.get("items", [])[:5]:
            print(f"  {i['title'][:90]}\n    {i['link']}")

    def _ask(self, v: Visit, question: str) -> str:
        answers: queue.Queue[str] = queue.Queue()
        print(question, end=" ", flush=True)
        threading.Thread(target=lambda: answers.put(input()), daemon=True).start()
        while answers.empty():
            v.page.wait_for_timeout(100)
        return answers.get().strip()

    def wait(self, v: Visit, *wanted: str):
        if "details" not in wanted:
            return super().wait(v, *wanted)
        inputs = {}
        for o in self.detail["may_change"]:
            if called := self._ask(v, f"If {o['what']} may change between runs, give it a short name, or press Enter:"):
                inputs[_short(called)] = o["value"]
        keep = [w.strip() for w in self._ask(v, "Show only results with certain words? List them with commas, or press Enter:").split(",") if w.strip()]
        return "details", {"inputs": inputs, "keep": keep}
