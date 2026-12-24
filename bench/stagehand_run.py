"""The Stagehand baseline: give it the saved action on the broken page and see what it uses.

python -m bench.stagehand_run [dev]

Stagehand 4.5 heals only when a saved action is passed to act() with selfHeal on, which is not its
default, and never when it replays from its own cache. So that is how it is run here. It keeps the
address it would have recorded (a path through the page), the instruction, and the same local model.
Its cases run one at a time, because they share the GPU.
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

from amber.dom import candidates
from amber.session import Session, prepare
from bench.apps.catalog import APPS
from bench.apps.common import instance, log_in
from bench.apps.data import data_for
from bench.cases import Repair, Scene, load
from bench.harness import workflow
from bench.observe import same_control
from bench.propose_all import store, stored, unload
from bench.snapshot import reach, saved

HERE = Path(__file__).with_name("stagehand")
VERSION = json.loads((HERE / "package.json").read_text())["dependencies"]["@browserbasehq/stagehand"]
KEEP_LOGIN = """if (location.origin === ORIGIN && !sessionStorage.getItem('amber')) {
  sessionStorage.setItem('amber', '1');
  for (const i of ITEMS) localStorage.setItem(i.name, i.value);
}"""
# Notes which listed control an event lands on, before the page reacts.
WATCH = """([els, name]) => {
  const note = (e) => { if (!e.isTrusted && e.type === 'click') return;
    const path = e.composedPath(); const i = els.findIndex((x) => path.includes(x)); window[name](i, e.type); };
  for (const t of ['click', 'input']) document.addEventListener(t, note, true);
}"""


def run_one(p, node, case: Repair) -> dict:
    app = APPS[case.app]
    scene = Scene(case)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with instance(app, case.version, scene.data or data_for(app.name, case.version)) as inst, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        plain = p.chromium.launch()
        state = log_in(plain, inst)
        plain.close()
        # Stagehand works through a browser extension, which needs a full browser and a real profile.
        context = p.chromium.launch_persistent_context(
            folder, channel="chromium", headless=True, base_url=inst.base_url, viewport={"width": 1280, "height": 900}, service_workers="block",
            args=[f"--remote-debugging-port={port}", "--enable-unsafe-extension-debugging", "--remote-allow-origins=*"],
            ignore_default_args=["--disable-extensions"])
        try:
            context.add_cookies(state["cookies"])
            for origin in state["origins"]:  # some apps keep the login in local storage instead
                context.add_init_script(KEEP_LOGIN.replace("ORIGIN", json.dumps(origin["origin"]))
                                        .replace("ITEMS", json.dumps(origin["localStorage"])))
            session = Session(page=None)  # type: ignore[arg-type]
            prepare(context, session, inst.base_url, scene.script)
            session.page = context.pages[0]
            touched: list[int] = []
            context.expose_function("__amberTouched", lambda i, kind: touched.append(i))
            made = workflow(case.the_task).with_inputs()
            index, _ = reach(session, scene, made)
            step = made.steps[index]
            session.settle()
            found, handles = candidates(session.page)
            session.page.evaluate(WATCH, [handles, "__amberTouched"])
            was = step.target["fingerprint"]
            action = {"selector": was["css"], "description": f"{was.get('name') or 'unnamed'} {was.get('role', '')}".strip(),
                      "method": {"select": "selectOptionFromDropdown"}.get(step.action, step.action), "arguments": [step.value] if step.value else []}
            started = time.monotonic()
            node.stdin.write(json.dumps({"cdpUrl": f"http://127.0.0.1:{port}", "action": action}) + "\n")
            node.stdin.flush()
            # Playwright only delivers events while it is being used, so keep it turning over.
            reply = _read(node, session)
            took = time.monotonic() - started
            session.page.wait_for_timeout(300)
        finally:
            try:
                context.close()
            except Error:
                pass
    if not reply["ok"] or "CDP" in reply["result"].get("message", ""):
        # The tool did not get to try, so this says nothing about how well it repairs.
        raise RuntimeError(reply.get("error") or reply["result"]["message"])
    snap = saved(case)
    index = touched[0] if touched else None
    out = {"index": index if index is not None and index >= 0 else None, "confidence": 1.0, "seconds": round(took, 2),
           "picked": found[index]["name"][:80] if index is not None and index >= 0 else None,
           "acted": bool(reply["ok"] and reply["result"].get("success")), "model_calls": reply["calls"], "tokens": reply["tokens"],
           "outside_list": index == -1, "message": (reply.get("error") or reply["result"].get("message", ""))[:200]}
    then = snap["candidates"][index] if index is not None and index < len(snap["candidates"]) else {}
    if out["index"] is not None and (found[index]["role"], found[index]["name"]) != (then.get("role"), then.get("name")):
        # The page drew its controls in another order than when it was captured.
        out["index"] = same_control(snap["candidates"], index, found[index])
        if out["index"] is None:
            raise RuntimeError(f"{found[index]['name']!r} was not on the captured page")
    return out


def _read(node, session) -> dict:
    import queue
    import threading
    box: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: box.put(node.stdout.readline()), daemon=True).start()
    deadline = time.monotonic() + 90
    while box.empty():
        if time.monotonic() > deadline:
            raise TimeoutError("Stagehand did not answer")
        try:
            session.page.wait_for_timeout(50)
        except Error:
            time.sleep(0.05)
    return json.loads(box.get())


def start_node():
    return subprocess.Popen(["node", str(HERE / "act.mjs")], cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8")


def main(which: str = "dev", limit: str = "0") -> int:
    answers = stored("stagehand", which)
    todo = [c for c in load(which) if c.id not in answers]
    todo = todo[:int(limit)] if int(limit) else todo
    node, failed = start_node(), 0
    with sync_playwright() as p:
        for n, case in enumerate(todo):
            try:
                answers[case.id] = run_one(p, node, case)
            except Exception as e:
                failed += 1
                print(f"{case.id}: {type(e).__name__}: {str(e)[:200]}", flush=True)
                node.kill()
                node = start_node()
            if n % 30 == 29:
                unload()
            if n % 20 == 19 or case is todo[-1]:
                store("stagehand", which, answers, f"@browserbasehq/stagehand {VERSION}, selfHeal on, qwen3.5:4b")
    node.kill()
    print(f"stagehand {which}: {len(answers)} answered, {failed} failed")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
