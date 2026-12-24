"""A browser page that can only reach the app, and that logs every request."""
from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass, field
from typing import Iterator
from urllib.parse import urlsplit

from playwright.sync_api import Browser, BrowserContext, Error, Page

from .dom import changes_data, url_shape


@dataclass
class Session:
    page: Page
    requests: list[dict] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    _open: dict = field(default_factory=dict)  # request -> when it started

    def settle(self, seconds: float = 10.0) -> None:
        """Wait until the page is ready to use: nothing is loading and nothing is being drawn.

        A page can look finished while its data is still on the way, and a click made then is lost.
        Requests open for over three seconds are taken to be live connections, which never finish.
        """
        deadline = time.monotonic() + seconds
        last, same = None, 0
        while time.monotonic() < deadline and same < 3:
            busy = any(time.monotonic() - t < 3 for t in list(self._open.values()))
            try:
                now = None if busy else self.page.evaluate(
                    "document.readyState === 'complete' && document.body.innerText.trim() && "
                    "document.querySelectorAll('*').length + '|' + document.body.innerText + location.href")
            except Error:  # navigated while being read
                now = None
            same = same + 1 if now and now == last else 0
            last = now
            self.page.wait_for_timeout(80)

    def data_changes(self, since: int = 0) -> list[str]:
        """Data-changing requests, as 'METHOD /shape', from a position in the request log."""
        return [f"{r['method']} {url_shape(r['url'])}" for r in self.requests[since:]
                if changes_data(r["method"], r["url"], r["kind"])]


def prepare(context: BrowserContext, session: Session, base_url: str, init_script: str | None = None) -> None:
    """Log every request and refuse any that leaves the app."""
    allowed = urlsplit(base_url).netloc
    context.set_default_timeout(5000)
    if init_script:
        context.add_init_script(init_script)

    def gate(route):
        if urlsplit(route.request.url).netloc == allowed:
            route.continue_()
        else:
            session.blocked.append(route.request.url)
            route.abort()

    def started(r):
        session.requests.append({"method": r.method, "url": r.url, "kind": r.resource_type, "request": r})
        if r.resource_type in ("document", "xhr", "fetch"):  # images and workers may never finish
            session._open[r] = time.monotonic()

    context.route("**/*", gate)
    context.on("request", started)
    for ended in ("requestfinished", "requestfailed"):
        context.on(ended, lambda r: session._open.pop(r, None))


@contextlib.contextmanager
def open_session(browser: Browser, base_url: str, storage_state: dict | None = None,
                 init_script: str | None = None) -> Iterator[Session]:
    context = browser.new_context(base_url=base_url, storage_state=storage_state,
                                  viewport={"width": 1280, "height": 900}, service_workers="block")
    session = Session(page=None)  # type: ignore[arg-type]
    prepare(context, session, base_url, init_script)
    session.page = context.new_page()
    try:
        yield session
    finally:
        context.close()
