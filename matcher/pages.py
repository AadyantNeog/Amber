"""Step 1 of the training data: read every page of the training apps.

python -m matcher.pages     writes .cache/train/pages.json
"""
from __future__ import annotations

import contextlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

from amber.dom import candidates
from bench.apps.common import App, log_in, settle
from bench.apps.data import running
from bench.drift import visit
from matcher.apps import TRAIN

FOLDER = Path(__file__).resolve().parents[1] / ".cache" / "train"


@contextlib.contextmanager
def signed_in(app: App, version: str):
    with sync_playwright() as p, running(app, version) as inst:
        browser = p.chromium.launch()
        context = browser.new_context(base_url=inst.base_url, viewport={"width": 1280, "height": 900},
                                      storage_state=log_in(browser, inst) if app.login[0] else None)
        page = context.new_page()
        page.set_default_timeout(15_000)
        yield page
        browser.close()


def open_page(page, path: str) -> None:
    visit(page, path)
    if "#" in path:  # some apps go to their front page while signing in, whatever address was asked for
        page.evaluate("(h) => { location.hash = h; }", path.split("#", 1)[1])
        settle(page)


def read(job: tuple[str, str]) -> list[dict]:
    name, version = job
    out, seen = [], set()
    with signed_in(TRAIN[name], version) as page:
        for path in TRAIN[name].pages:
            open_page(page, path)
            found = candidates(page)[0]
            look = json.dumps([(c["role"], c["name"]) for c in found])
            if look not in seen:  # the same page under two addresses teaches nothing new
                seen.add(look)
                out.append({"app": name, "version": version, "path": path, "candidates": found})
    return out


def jobs() -> list[tuple[str, str]]:
    return [(a.name, v) for a in TRAIN.values() for v in (a.base, *a.upgrades)]


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        pages = [p for some in pool.map(read, jobs()) for p in some]
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    names = {c["name"] for p in pages for c in p["candidates"] if c["name"]}
    print(f"{len(pages)} pages, {sum(len(p['candidates']) for p in pages)} controls, {len(names)} different names")
    for a in TRAIN:
        print(f"  {a}: {[len(p['candidates']) for p in pages if p['app'] == a]}")
    sys.exit(0)
