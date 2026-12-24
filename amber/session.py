"""A browser page that can only reach the app, and that logs every request."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import Iterator
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Page

from .dom import changes_data, url_shape


@dataclass
class Session:
    page: Page
    requests: list[dict] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)

    def data_changes(self, since: int = 0) -> list[str]:
        """Data-changing requests, as 'METHOD /shape', from a position in the request log."""
        return [f"{r['method']} {url_shape(r['url'])}" for r in self.requests[since:]
                if changes_data(r["method"], r["url"])]


@contextlib.contextmanager
def open_session(browser: Browser, base_url: str, storage_state: dict | None = None,
                 init_script: str | None = None) -> Iterator[Session]:
    allowed = urlsplit(base_url).netloc
    context = browser.new_context(base_url=base_url, storage_state=storage_state,
                                  viewport={"width": 1280, "height": 900}, service_workers="block")
    context.set_default_timeout(5000)
    if init_script:
        context.add_init_script(init_script)
    session = Session(page=None)  # type: ignore[arg-type]

    def gate(route):
        if urlsplit(route.request.url).netloc == allowed:
            route.continue_()
        else:
            session.blocked.append(route.request.url)
            route.abort()

    context.route("**/*", gate)
    context.on("request", lambda r: session.requests.append({"method": r.method, "url": r.url, "request": r}))
    session.page = context.new_page()
    try:
        yield session
    finally:
        context.close()
