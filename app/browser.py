"""A browser page on one site that can look but not touch.

Every request that could change data is stopped before it leaves, so a wrong click costs nothing, and
a repair can be tried on the real site. Pages the site closes to automated visitors are not opened.
"""
from __future__ import annotations

import contextlib
import re
import time
from dataclasses import dataclass, field
from typing import Iterator
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Browser, Error

from amber.dom import changes_data, url_shape
from amber.session import Session

from .rules import Rules

ARRIVE_SECONDS = 10.0
_NOT_FOUND = re.compile(r"\b404\b|page not found|not found|can.t find (the|that) page", re.I)
_DATE = re.compile(r"\d{4}-(?:W?\d{1,2})(?:-\d{1,2})?")
_last_load: dict[str, float] = {}  # site -> when a page was last opened, shared by every visit


def loose(address: str) -> str:
    """An address with dates and ids left open, so that this week's page matches last week's."""
    return _DATE.sub("{date}", url_shape(address)).rstrip("/") or "/"


@dataclass
class Visit(Session):
    site: str = ""
    rules: Rules = field(default_factory=Rules)
    status: int = 200  # of the page now open
    refused: str = ""  # why the last attempt to open a page was stopped

    def wait_turn(self) -> None:
        """Keep the pause the site asks for between page loads."""
        while (left := _last_load.get(self.site, 0) + self.rules.pause - time.monotonic()) > 0:
            self.page.wait_for_timeout(min(left, 1) * 1000)

    def goto(self, path: str) -> None:
        self.wait_turn()
        self.page.goto(path, wait_until="domcontentloaded", timeout=30000)

    def arrive(self, wanted: str | None) -> bool:
        """Wait for the recorded address, then for the page to be still. Says whether it got there."""
        end = time.monotonic() + ARRIVE_SECONDS
        while wanted and loose(self.page.url) != loose(wanted) and time.monotonic() < end and not self.refused:
            self.page.wait_for_timeout(100)
        self.settle()
        return not wanted or loose(self.page.url) == loose(wanted)

    def problem(self) -> str:
        """Why this page cannot be used, or ''."""
        if self.refused:
            return self.refused
        if urlsplit(self.page.url).netloc != urlsplit(self.site).netloc:
            return f"the site sent Amber elsewhere: {urlsplit(self.page.url).netloc}"
        if not self.rules.allows(self.page.url):
            return f"the site asks automated visitors not to open {urlsplit(self.page.url).path}"
        if self.status >= 400:
            return f"the site answered with error {self.status}"
        with contextlib.suppress(Error):
            top = self.page.evaluate("[document.title, ...[...document.querySelectorAll('h1')].map((h) => h.innerText)].join(' | ')")
            if _NOT_FOUND.search(top):
                return "the page says it was not found"
        return ""


def same_site(site: str, here: str, href: str) -> bool:
    return urlsplit(urljoin(here, href)).netloc == urlsplit(site).netloc


@contextlib.contextmanager
def visit(browser: Browser, site: str, rules: Rules, script: str | None = None) -> Iterator[Visit]:
    host = urlsplit(site).netloc
    context = browser.new_context(base_url=site, viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=False)
    context.set_default_timeout(8000)
    if script:
        context.add_init_script(script)
    v = Visit(page=None, site=site, rules=rules)  # type: ignore[arg-type]

    def main_page(request) -> bool:
        try:
            return request.is_navigation_request() and request.frame.parent_frame is None
        except Error:
            return True  # a page that is only just opening

    def gate(route) -> None:
        request, why = route.request, ""
        if changes_data(request.method, request.url, request.resource_type):
            v.blocked.append(f"{request.method} {request.url}")
            return route.abort()
        if main_page(request):
            if urlsplit(request.url).netloc != host:
                why = f"that leads to another site: {urlsplit(request.url).netloc}"
            elif not rules.allows(request.url):
                why = f"the site asks automated visitors not to open {urlsplit(request.url).path}"
            if why:
                v.refused = why
                return route.abort()
            _last_load[site] = time.monotonic()
        route.continue_()

    def started(request) -> None:
        v.requests.append({"method": request.method, "url": request.url, "kind": request.resource_type, "request": request})
        if request.resource_type in ("document", "xhr", "fetch"):
            v._open[request] = time.monotonic()

    def answered(response) -> None:
        if main_page(response.request) and not 300 <= response.status < 400:
            v.status = response.status

    context.route("**/*", gate)
    context.route_web_socket("**/*", lambda socket: socket.close())  # these can send data too
    context.on("request", started)
    context.on("response", answered)
    for ended in ("requestfinished", "requestfailed"):
        context.on(ended, lambda r: v._open.pop(r, None))
    v.page = context.new_page()
    # A link that opens a second window would leave Amber looking at the first one.
    context.on("page", lambda extra: (setattr(v, "refused", "that opened a second window"), extra.close()) if extra != v.page else None)
    try:
        yield v
    finally:
        context.close()
