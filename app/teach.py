"""Learn a task from one demonstration: the steps, then one example of what to collect."""
from __future__ import annotations

import queue
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Browser, ElementHandle

from amber.compile import compile_recording
from amber.dom import HELPERS, url_shape
from amber.record import _LISTENER, Recorder

from . import collect
from .browser import Visit, visit
from .collect import Collect
from .engine import run
from .rules import Rules, read as read_rules
from .task import Task, save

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
_POINT = """() => new Promise((done) => {
  const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  const end = (e) => {
    stop(e);
    for (const k of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) window.removeEventListener(k, stop, true);
    window.removeEventListener('click', end, true);
    let t = e.target;
    const same = (a, b) => a.innerText?.trim() === b?.innerText?.trim();
    while (/^(SPAN|B|EM|I|STRONG|MARK|SMALL)$/.test(t.tagName) && same(t, t.parentElement)) t = t.parentElement;
    done(t);
  };
  for (const k of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) window.addEventListener(k, stop, true);
  window.addEventListener('click', end, true);
})"""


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
        self.opened_at = url_shape(v.page.url)
        if why := v.problem():
            raise PermissionError(why)

    def finish(self) -> dict:
        page = self.session.page
        page.wait_for_timeout(1500)  # a search often waits for the typing to stop
        self.session.settle()
        if why := self.session.problem():
            raise ValueError(f"the page you ended on cannot be used: {why}")
        self.events = joined(self.events)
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
    return Task(name, title or name.replace("-", " ").capitalize(), v.site, flow, Collect(item, links, len(items), keep or [])), items


def prove(browser: Browser, task: Task, items: list[dict], rules: Rules) -> None:
    """Repeat the task in a fresh browser. It is worth saving only if it finds the same things."""
    again = run(browser, task, rules=rules)
    if again.status != "ok":
        raise ValueError(f"it could not be repeated: {again.note}")
    wanted = {i["link"] or i["title"] for i in collect.kept(task.collect, items)}
    got = {i["link"] or i["title"] for i in again.items}
    if len(wanted & got) < 0.8 * len(wanted):
        raise ValueError(f"repeating it found other things: {len(wanted & got)} of {len(wanted)} items were the same")


def split(address: str) -> tuple[str, str]:
    u = urlsplit(address if "://" in address else f"https://{address}")
    return f"{u.scheme}://{u.netloc}", (u.path or "/") + (f"?{u.query}" if u.query else "")


def ask(v: Visit, question: str) -> str:
    """Wait for an answer in the terminal while keeping the browser alive."""
    answers: queue.Queue[str] = queue.Queue()
    print(question, end=" ", flush=True)
    threading.Thread(target=lambda: answers.put(input()), daemon=True).start()
    while answers.empty():
        v.page.wait_for_timeout(100)
    return answers.get().strip()


def interactive(browser: Browser, name: str, address: str, home: Path | None = None) -> Task:
    """`browser` must be one the person can see."""
    site, path = split(address)
    rules = read_rules(site)
    if not rules.allows(site + path):
        raise PermissionError(f"{site} asks automated visitors not to open {path}")
    with visit(browser, site, rules) as v:
        teacher = Teacher(v, path)
        ask(v, "Do the task in the browser window, up to the page with the results.\nThen press Enter here:")
        recording = teacher.finish()
        while True:
            print("Now click the title of one result in the browser. The others will be found from it.")
            example = v.page.evaluate_handle(_POINT).as_element()
            _, items = make(teacher, recording, example, name)
            print(f"\nFound {len(items)}. The first few:")
            for i in items[:5]:
                print(f"  {i['title'][:90]}\n    {i['link']}")
            if ask(v, "\nIs that right? (y/n)").lower().startswith("y"):
                break
        inputs = {}
        for s in recording["steps"]:
            if s["kind"] in ("fill", "search") and s["value"]:
                if called := ask(v, f"You typed “{s['value']}”. If it may change between runs, give it a short name, or press Enter:"):
                    inputs[re.sub(r"\W+", "_", called)] = s["value"]
        keep = [w.strip() for w in ask(v, "Keep only results with certain words? List them with commas, or press Enter:").split(",") if w.strip()]
        task, items = make(teacher, recording, example, name, inputs=inputs, keep=keep)
        print("Repeating it once to be sure...")
    prove(browser, task, items, rules)
    save(task, home)
    return task
