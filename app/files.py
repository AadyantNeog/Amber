"""Saving a paper or another PDF that a list links to, one at a time and only when asked."""
from __future__ import annotations

import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .browser import _last_load
from .rules import read as read_rules
from .store import plain_name

LARGEST = 60_000_000
_one_at_a_time = threading.Lock()


class _SameSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, new):
        if urlsplit(new).netloc != urlsplit(request.full_url).netloc:
            raise PermissionError(f"the file has moved to another site: {urlsplit(new).netloc}")
        return super().redirect_request(request, fp, code, msg, headers, new)


def save_pdf(address: str, title: str, folder: Path) -> Path:
    u = urlsplit(address)
    if u.scheme not in ("http", "https"):
        raise ValueError("that is not a web address")
    site = f"{u.scheme}://{u.netloc}"
    path = folder / f"{plain_name(title)}.pdf"
    if path.exists():
        return path
    with _one_at_a_time:
        rules = read_rules(site)
        if not rules.allows(address):
            raise PermissionError(f"{u.netloc} asks automated visitors not to open that file")
        time.sleep(max(0.0, _last_load.get(site, 0) + rules.pause - time.monotonic()))
        _last_load[site] = time.monotonic()
        request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0 (compatible; personal page reader)"})
        with urllib.request.build_opener(_SameSite).open(request, timeout=60) as reply:
            data = reply.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise ValueError("the file is larger than 60 MB")
    if not data.startswith(b"%PDF"):
        raise ValueError("the site did not send a PDF")
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path
