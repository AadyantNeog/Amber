"""Amber's own page, served only to this computer.

Other websites open in the same browser must not be able to give Amber orders. So the server listens on
this computer alone, answers only to its own name, and wants a secret that only its own page is given.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
import urllib.request
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import Error, sync_playwright

from . import collect, work
from .files import save_pdf
from .store import Store, plain_name
from .task import EXAMPLES, add_also, drop_also, everything, folder, options, remove, undo
from .teach import Stopped, Talk, lesson

PORT = int(os.environ.get("AMBER_PORT") or 8765)
PAGE = Path(__file__).with_name("page")
KINDS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".jpg": "image/jpeg", ".pdf": "application/pdf", ".svg": "image/svg+xml"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two programs answer on one port


class Refused(Exception):
    """An order that cannot be followed. The message is shown to the person."""


class Amber:
    """Everything the page can see and ask for."""

    def __init__(self, home: Path | None = None):
        self.home, self.store = home, Store(home)
        self.lock = threading.Lock()
        self.running: dict[str, str] = {}  # run name -> waiting | running
        self.talk: Talk | None = None
        self.lesson: dict | None = None
        self.trouble = ""
        self.stop = threading.Event()
        self.unseen = False  # tests teach without a visible window

    # What the page shows

    def state(self) -> dict:
        fresh, tasks = self.store.fresh(), []
        for j in work.jobs(home=self.home):
            last, keep = self.store.last(j.name), j.task.collect.keep
            tasks.append({
                "name": j.name, "task": j.task.name, "title": j.title, "site": j.task.site, "values": j.values, "keep": keep,
                "status": self.running.get(j.name) or ("new" if not last else "check" if work.waiting(last) else
                                                       "set aside" if last["status"] == "check" and last["answer"] != "approved" else
                                                       "wrong" if last["answer"] == "wrong" else last["status"]),
                "last": last and {"at": last["at"], "note": last["note"], "found": len(collect.kept(j.task.collect, last["items"]))},
                "fresh": collect.kept(j.task.collect, fresh.get(j.name, []))})
        return {"tasks": tasks, "daily": self.store.setting("daily"), "busy": bool(self.running), "lesson": self.lesson, "trouble": self.trouble,
                "record": self.record(), "today": date.today().isoformat()}

    def record(self) -> dict:
        """How it has gone so far, counted per run."""
        runs = self.store.runs(limit=100_000)
        count = lambda test: sum(map(test, runs))
        return {"runs": len(runs), "days": len({r["at"][:10] for r in runs}),
                "fine": count(lambda r: r["status"] == "ok" and r["answer"] != "wrong"), "repaired": count(lambda r: r["status"] == "repaired" and r["answer"] != "wrong"),
                "asked": count(lambda r: r["status"] == "check"), "failed": count(lambda r: r["status"] == "failed"),
                "wrong": count(lambda r: r["answer"] == "wrong" and r["status"] in ("ok", "repaired"))}

    def task(self, name: str) -> dict:
        job = self._job(name)
        t, last = job.task, self.store.last(name)
        items, source = self.store.listing(name)
        read_until = self.store.setting("read", 0)
        saved = {p.stem for p in self._files(name).glob("*.pdf")}
        shown = [{**i, "fresh": i["first_run"] > read_until, "saved": plain_name(i["title"]) in saved} for i in collect.kept(t.collect, items)]
        return {
            "name": name, "task": t.name, "title": job.title, "own_title": work.Job(t, {}).title, "site": t.site, "values": job.values,
            "inputs": t.workflow.inputs, "keep": t.collect.keep, "pages": t.collect.pages, "version": t.workflow.version,
            "history": t.workflow.history[::-1][:10], "steps": [self._step(s) for s in t.workflow.steps],
            "status": self.running.get(name, ""), "items": shown[:3000], "hidden": len(items) - len(shown),
            "from": source and {"id": source["id"], "at": source["at"], "status": source["status"]},
            "review": self._review(last) if work.waiting(last) else None,
            "runs": self.store.runs(name), "pictures": last["pictures"] if last else []}

    @staticmethod
    def _step(step) -> str:
        from .engine import label
        return label(step) + (f": {step.value}" if step.action in ("fill", "search", "select") else "")

    def _review(self, run: dict) -> dict:
        return {"id": run["id"], "at": run["at"], "note": run["note"], "changes": [p.says for p in run["patches"]], "address": run["address"],
                "items": run["items"][:200], "found": len(run["items"]), "pictures": run["pictures"]}

    def _job(self, name: str) -> work.Job:
        for j in work.jobs(home=self.home):
            if j.name == name:
                return j
        raise Refused("There is no such task any more.")

    def _files(self, name: str) -> Path:
        return self.store.home / "files" / plain_name(name)

    # What the page can ask for

    def do(self, order: str, said: dict) -> dict:
        orders = {"run": self.run, "approve": self.approve, "dismiss": self.dismiss, "wrong": self.wrong, "undo": self.undo, "read": self.read,
                  "options": self.options, "also": self.also, "drop": self.drop, "remove": self.remove, "daily": self.daily, "pdf": self.pdf,
                  "teach": self.teach, "answer": self.answer}
        if order not in orders:
            raise Refused("Amber does not know that order.")
        return orders[order](said) or {}

    def run(self, said: dict) -> None:
        wanted = work.jobs(said.get("names") or None, self.home)
        with self.lock:
            wanted = [j for j in wanted if j.name not in self.running]
            self.running.update({j.name: "waiting" for j in wanted})
        if wanted:
            threading.Thread(target=self._run, args=(wanted,), daemon=True).start()

    def _run(self, wanted: list[work.Job]) -> None:
        def tell(job: work.Job, what: str) -> None:
            with self.lock:
                self.running.pop(job.name, None) if what == "done" else self.running.__setitem__(job.name, what)
        try:
            self.trouble = ""
            work.run_jobs(wanted, self.home, tell)
        except Exception as e:  # nobody is watching this thread, so the page has to say it
            missing = "Executable doesn't exist" in str(e)
            self.trouble = "Amber's browser is not installed. Run this once: .venv/Scripts/python -m playwright install chromium" if missing \
                else f"The run stopped: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
        finally:
            with self.lock:
                for j in wanted:
                    self.running.pop(j.name, None)

    def _last(self, said: dict) -> dict:
        run = self.store.run(int(said["run"]))
        if not run:
            raise Refused("That run is not there any more.")
        return run

    def approve(self, said: dict) -> None:
        run = self._last(said)
        if run["id"] != self.store.last(run["task"])["id"]:
            raise Refused("There is a newer run of this task. Look at that one instead.")
        work.approve(run, self.home)

    def dismiss(self, said: dict) -> None:
        run = self._last(said)
        if work.waiting(run):
            self.store.answer(run, "dismissed")

    def wrong(self, said: dict) -> dict:
        """The person says a list that Amber trusted is wrong. A repair saved by that run is taken back."""
        run = self._last(said)
        self.store.answer(run, "wrong")
        name = run["task"].split(" ")[0]
        history = everything(self.home)[name].workflow.history
        if run["status"] == "repaired" and history and history[-1]["changes"] == [p.says for p in run["patches"]]:
            undo(name, self.home)
            return {"undone": True}
        return {}

    def undo(self, said: dict) -> None:
        undo(self._job(said["name"]).task.name, self.home)

    def read(self, _said: dict) -> None:
        self.store.read_all()

    def options(self, said: dict) -> None:
        options(self._job(said["name"]).task.name, self.home, said.get("title"), said.get("keep"), said.get("pages"))

    def also(self, said: dict) -> dict:
        task = self._job(said["name"]).task
        values = {k: v.strip() for k, v in said["values"].items() if v.strip() and v.strip() != task.workflow.inputs.get(k)}
        if not values:
            raise Refused("Give at least one different value.")
        if any(not v.isprintable() or len(v) > 100 for v in values.values()):
            raise Refused("That value cannot be used.")
        add_also(task.name, values, self.home)
        return {"name": work.Job(task, values).name}

    def drop(self, said: dict) -> None:
        job = self._job(said["name"])
        drop_also(job.task.name, job.values, self.home)
        self.store.forget(job.name)

    def remove(self, said: dict) -> None:
        name = self._job(said["name"]).task.name
        for j in work.jobs([name], self.home):
            self.store.forget(j.name)
        remove(name, self.home)

    def daily(self, said: dict) -> None:
        at = said.get("at")
        if at is not None:
            try:
                at = datetime.strptime(at, "%H:%M").strftime("%H:%M")
            except ValueError:
                raise Refused("Give a time such as 08:00.") from None
        self.store.set("daily", at)

    def due(self, now: datetime) -> bool:
        """Whether today's daily run is still to be made. One missed while Amber was closed is made on opening."""
        at = self.store.setting("daily")
        return bool(at) and now.strftime("%H:%M") >= at and self.store.setting("daily done") != now.date().isoformat()

    def keep_time(self) -> None:
        while not self.stop.wait(5):
            if self.due(now := datetime.now()) and not self.running:
                self.store.set("daily done", now.date().isoformat())
                self.run({})

    def pdf(self, said: dict) -> dict:
        items, _ = self.store.listing(said["name"])
        item = next((i for i in items if i.get("file") and i["file"] == said["file"]), None)
        if not item:  # only files that a list really linked to
            raise Refused("That file is not on the list any more.")
        path = save_pdf(item["file"], item["title"], self._files(said["name"]))
        return {"open": f"/files/{path.parent.name}/{path.name}"}

    def teach(self, said: dict) -> None:
        with self.lock:
            if self.talk:
                raise Refused("A lesson is already open.")
            title, address = said["title"].strip()[:120], said["address"].strip()
            if not title or "." not in address and "localhost" not in address and "127.0.0.1" not in address:
                raise Refused("Give the task a name, and the full address of the page to start on.")
            known, stem = {p.stem for place in (EXAMPLES, folder(self.home)) for p in place.glob("*.yaml")}, plain_name(title).lower().replace("_", "-")[:40].strip("-=") or "task"
            name = next(n for n in (stem, *(f"{stem}-{i}" for i in range(2, 1000))) if n not in known)
            self.talk = Talk()
            self.lesson = {"stage": "opening", "text": "Opening a window…", "title": title}
        self.talk.changed = lambda: self._lesson(title, stage=self.talk.stage, **self.talk.detail)
        threading.Thread(target=self._teach, args=(name, title, address), daemon=True).start()

    def _lesson(self, title: str, **what) -> None:
        self.lesson = {"title": title, **what}

    def _teach(self, name: str, title: str, address: str) -> None:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.unseen)
                task = lesson(browser, name, address, self.talk, self.home)
            self._lesson(title, stage="saved", text=f"Saved “{task.title}”.", name=name)
        except Stopped:
            self.lesson = None
        except Exception as e:  # whatever went wrong, the person should be told and can start again
            why = str(e).splitlines()[0] if str(e) else type(e).__name__
            if isinstance(e, Error) and "closed" in why:
                why = "the window was closed"
            self._lesson(title, stage="failed", text=f"Not saved: {why}.")
        finally:
            self.talk = None

    def answer(self, said: dict) -> None:
        if self.talk:
            self.talk.press(said["what"], said.get("with"))
        elif self.lesson and said["what"] == "stop":
            self.lesson = None


def handler(amber: Amber, secret: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                         "Cross-Origin-Resource-Policy": "same-origin", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                         "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, what, code: int = 200) -> None:
            self._send(code, json.dumps(what, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _ours(self, needs_secret: bool) -> bool:
            port = self.server.server_port
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self._json({"error": "wrong host"}, 403)
            elif needs_secret and not secrets.compare_digest(self.headers.get("X-Amber", ""), secret):
                self._json({"error": "This page is out of date. Reload it."}, 403)
            else:
                return True
            return False

        def do_GET(self) -> None:
            u = urlsplit(self.path)
            if not self._ours(u.path.startswith("/api/")):
                return
            try:
                if u.path == "/hello":
                    return self._send(200, b"amber", "text/plain")
                if u.path == "/api/state":
                    return self._json(amber.state())
                if u.path == "/api/task":
                    return self._json(amber.task(parse_qs(u.query)["name"][0]))
                if u.path == "/":
                    page = (PAGE / "index.html").read_text(encoding="utf-8").replace("SECRET", secret)
                    return self._send(200, page.encode(), KINDS[".html"])
                for start, place in (("/pictures/", amber.store.home / "pictures"), ("/files/", amber.store.home / "files"), ("/", PAGE)):
                    if u.path.startswith(start):
                        path = (place / unquote(u.path.removeprefix(start))).resolve()
                        if path.is_relative_to(place.resolve()) and path.is_file() and path.suffix in KINDS:
                            return self._send(200, path.read_bytes(), KINDS[path.suffix])
                        break
                self._json({"error": "not found"}, 404)
            except Refused as e:
                self._json({"error": str(e)}, 404)

        def do_POST(self) -> None:
            if not self._ours(True):
                return
            try:
                said = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000)) or b"{}")
                self._json(amber.do(self.path.removeprefix("/api/"), said))
            except (Refused, OSError, ValueError) as e:
                self._json({"error": str(e)}, 400)
            except (KeyError, TypeError, AttributeError):
                self._json({"error": "Something was missing from that order."}, 400)

        def log_message(self, *_):
            pass

    return Handler


def start(home: Path | None = None, port: int = PORT) -> tuple[ThreadingHTTPServer, Amber]:
    amber = Amber(home)
    server = Server(("127.0.0.1", port), handler(amber, secrets.token_urlsafe(24)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=amber.keep_time, daemon=True).start()
    return server, amber


def _already_open() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/hello", timeout=2) as r:
            return r.read() == b"amber"
    except OSError:
        return False


def serve(open_browser: bool = True) -> int:
    address = f"http://127.0.0.1:{PORT}"
    if not _already_open():
        try:
            server, amber = start()
        except OSError:
            raise SystemExit(f"Port {PORT} is used by another program, so Amber cannot open its page.") from None
        print(f"Amber is open at {address}\nLeave this window open while you use it. Close it, or press Ctrl+C, to stop.")
    else:
        server = None
        print(f"Amber is already open at {address}")
    if open_browser:
        webbrowser.open(address)
    try:
        while server:
            time.sleep(1)
    except KeyboardInterrupt:
        amber.stop.set()
        server.shutdown()
    return 0
