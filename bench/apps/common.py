"""Throwaway copies of any app version, started from a saved data folder."""
from __future__ import annotations

import contextlib
import io
import json
import socket
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from playwright.sync_api import Browser, Error, Page

LABEL = "amber.bench=1"


def docker(*args: str, stdin: bytes | None = None) -> bytes:
    done = subprocess.run(["docker", *args], input=stdin, capture_output=True, timeout=120)
    if done.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


@dataclass(frozen=True)
class App:
    name: str
    image: str
    port: int
    data: str  # the one folder holding the database and files
    database: str  # the SQLite file, inside the data folder
    login: tuple[str, str]  # only ever used on local throwaway copies
    login_path: str
    base: str  # the version workflows are recorded on
    upgrades: tuple[str, ...]  # newer versions tried in milestone 1b, oldest first
    chosen: tuple[str, ...]  # the ones the benchmark uses (spec section 5.5)
    pages: tuple[str, ...]  # "/path", or "/path > Text" to open the path and then click that text
    seed: Callable[[Instance], None]  # fills an empty copy through the app's own API
    # Tables that change just from starting up and logging in, so they say nothing about a workflow.
    # Maps a table to the columns to skip, or to () to skip the whole table.
    noise: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Requests the app makes by itself; a person would list these when reviewing a recording.
    background: tuple[str, ...] = ()
    # Seconds to wait before reading the data, on versions that save in the background.
    fresh: bool = False  # fill each version from scratch, for apps that cannot jump between these versions
    command: tuple[str, ...] = ()  # arguments for the container
    saves_late: dict[str, float] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    owner: int = 0  # user id that must own the data folder
    memory: str = "512m"
    # Generated keys left out of saved seeds, because the seeds are published. The app makes new ones.
    secrets: tuple[str, ...] = ()
    single_page: bool = False  # draws its pages in the browser, so the server's status code means little
    # Pages that newer versions keep at another address: {old path: (new path, ...)}
    moved: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Steps the planned workflows would take: (workflow, page, role, name). Fixed before any upgrade
    # was looked at, and limited to controls that can be seen without filling anything in.
    planned: tuple[tuple[str, str, str, str], ...] = ()


class Instance:
    def __init__(self, app: App, name: str, base_url: str):
        self.app, self.name, self.base_url = app, name, base_url

    def wait_ready(self, seconds: float = 90) -> None:
        deadline = time.monotonic() + seconds
        while True:
            with contextlib.suppress(OSError):
                with urllib.request.urlopen(self.base_url + self.app.login_path, timeout=3) as r:
                    if r.status == 200:
                        return
            if time.monotonic() > deadline:
                logs = subprocess.run(["docker", "logs", "--tail", "15", self.name], capture_output=True)
                raise TimeoutError(f"{self.name} did not start:\n{(logs.stdout + logs.stderr).decode(errors='replace')}")
            time.sleep(0.2)

    def call(self, method: str, path: str, body: dict | None = None, form: bytes | None = None, **headers):
        """One request to the app's API, for seeding."""
        data = form if form is not None else None if body is None else json.dumps(body).encode()
        kind = "application/x-www-form-urlencoded" if form is not None else "application/json"
        request = urllib.request.Request(self.base_url + path, data, {"Content-Type": kind, **headers}, method=method)
        with urllib.request.urlopen(request, timeout=20) as r:
            text = r.read()
        return json.loads(text) if text.strip() else None

    def save_data(self) -> bytes:
        """Stop the app and return its data folder as a tar, with owners and any database log intact."""
        docker("stop", "-t", "10", self.name)
        return docker("cp", f"{self.name}:{self.app.data}", "-")


    def final_database(self, folder: Path) -> Path:
        """Stop the app and copy its database out. Only the judge side of the harness uses this.

        These apps use write-ahead logging: recent changes can sit in a side file, so copying the
        database file alone sometimes gives stale data. Stopping first and taking the whole folder
        gives SQLite everything it needs to recover the true final state.
        """
        docker("kill", self.name)
        return unpack_database(self.app, docker("cp", f"{self.name}:{self.app.data}", "-"), folder)


def unpack_database(app: App, data: bytes, folder: Path) -> Path:
    top = app.data.rsplit("/", 1)[1]
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for item in tar:
            if item.isreg() and item.name.startswith(f"{top}/{app.database}"):
                target = folder / Path(item.name).name
                target.write_bytes(tar.extractfile(item).read())
    path = folder / Path(app.database).name
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("pragma wal_checkpoint(truncate)").fetchall()
    return path


def edit_database(app: App, data: bytes, sql: str, values: tuple) -> bytes:
    """The same data folder with one SQL statement applied, for planting text in an app's content."""
    with tempfile.TemporaryDirectory() as folder:
        path = unpack_database(app, data, Path(folder))
        with contextlib.closing(sqlite3.connect(path)) as db:
            if db.execute(sql, values).rowcount < 1:
                raise ValueError(f"nothing changed: {sql}")
            db.commit()
            db.execute("pragma wal_checkpoint(truncate)").fetchall()
        content = path.read_bytes()
    out, name = io.BytesIO(), f"{app.data.rsplit('/', 1)[1]}/{app.database}"
    with tarfile.open(fileobj=io.BytesIO(data)) as old, tarfile.open(fileobj=out, mode="w") as new:
        for item in old:
            if item.name == name:
                item.size = len(content)
                new.addfile(item, io.BytesIO(content))
            elif not item.name.startswith(name):  # leave out the old log, which is now merged
                new.addfile(item, old.extractfile(item) if item.isreg() else None)
    return out.getvalue()


def without_secrets(app: App, data: bytes) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(data)) as old, tarfile.open(fileobj=out, mode="w") as new:
        for item in old:
            if not item.name.startswith(app.secrets or ("\0",)):
                new.addfile(item, old.extractfile(item) if item.isreg() else None)
    return out.getvalue()


def _empty_folder(app: App) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        info = tarfile.TarInfo(app.data.rsplit("/", 1)[1])
        info.type, info.mode, info.uid, info.gid = tarfile.DIRTYPE, 0o755, app.owner, app.owner
        tar.addfile(info)
    return out.getvalue()


@contextlib.contextmanager
def instance(app: App, version: str, data: bytes | None = None):
    name = f"amber-{app.name}-{uuid.uuid4().hex[:8]}"
    # The port is chosen first because some apps must be told their own address ("{url}" in env).
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = [a for k, v in app.env.items() for a in ("-e", f"{k}={v.replace('{url}', url)}")]
    try:
        docker("create", "--name", name, "--label", LABEL, "--memory", app.memory, "--cpus", "2",
               "-p", f"127.0.0.1:{port}:{app.port}", *env, f"{app.image}:{version}", *app.command)
        docker("cp", "-", f"{name}:{app.data.rsplit('/', 1)[0] or '/'}", stdin=data or _empty_folder(app))
        docker("start", name)
        inst = Instance(app, name, url)
        inst.wait_ready()
        yield inst
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, timeout=60)


def settle(page: Page) -> None:
    """Wait until the page stops changing. Waiting for a quiet network is not enough: Gitea keeps a
    connection open for good, and the others keep drawing after they load."""
    last, same = None, 0
    for _ in range(150):
        try:
            # An empty page is still loading, however long it stays the same.
            now = page.evaluate("document.body.innerText.trim() && document.readyState === 'complete' && "
                                "document.querySelectorAll('*').length + '|' + document.body.innerText.length "
                                "+ location.href")
        except Error:  # navigated while being read
            now = None
        same = same + 1 if now and now == last else 0
        if same >= 5:
            return
        last = now
        page.wait_for_timeout(100)


def log_in(browser: Browser, inst: Instance) -> dict:
    """Log in through the page, which works the same across versions, and return the session."""
    user, password = inst.app.login
    with contextlib.closing(browser.new_context(base_url=inst.base_url)) as context:
        page = context.new_page()
        page.goto(inst.app.login_path)
        secret = page.locator("input[type=password]").first
        secret.wait_for(state="visible", timeout=30_000)
        # The name goes in the last text field before the password: a search box may come first.
        page.locator("xpath=(//input[@type='password'])[1]/preceding::input[not(@type) or @type='text' or @type='email']"
                     "[1]").fill(user)
        secret.fill(password)
        secret.press("Enter")
        page.wait_for_url(lambda url: "login" not in url and "signin" not in url, timeout=30_000)
        settle(page)
        return context.storage_state()
