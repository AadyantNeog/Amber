"""Milestone 1b: how many saved locators do real upgrades break?

python -m bench.drift seed [app ...]    make each app's data on its base version
python -m bench.drift names [app ...]   list controls on the base version (before any upgrade is looked at)
python -m bench.drift count [app ...]   count breaks on every upgrade

No repair system runs here. Each upgrade starts from the base version's own data, so the newer
version migrates it as a real upgrade would.
"""
from __future__ import annotations

import contextlib
import gzip
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from amber.dom import best_locator, candidates, describe, locate, url_shape
from amber.replay import resembles
from amber.session import open_session
from bench.apps.catalog import APPS
from bench.apps.common import App, instance, log_in, settle, without_secrets

SEEDS = Path(__file__).with_name("seeds")
RESULTS = Path(__file__).resolve().parents[1] / "results" / "m1b"
RUNNING = threading.Semaphore(5)  # app copies at once, across all apps
VERSION_TEXT = re.compile(r"\d+\.\d+\.\d+|\b[0-9a-f]{40}\b")  # footers naming the build always "break"


def seed(app: App) -> str:
    with instance(app, app.base) as inst:
        app.seed(inst)
        data = gzip.compress(without_secrets(app, inst.save_data()), mtime=0)
    SEEDS.mkdir(exist_ok=True)
    (SEEDS / f"{app.name}.tar.gz").write_bytes(data)
    return f"{app.name:<9} {app.base:<8} seeded, {len(data) / 1024:.0f} KB"


def load_seed(app: App) -> bytes:
    return gzip.decompress((SEEDS / f"{app.name}.tar.gz").read_bytes())


def visit(page: Page, spec: str) -> dict:
    """Open one page and say where it led. Redirects and error pages must not be counted as breaks."""
    path, _, then = spec.partition(" > ")
    reply = page.goto(path)
    settle(page)
    opened = True
    if then:
        opener = page.get_by_text(then, exact=True).filter(visible=True)
        if opened := opener.count() > 0:
            opener.first.click()
            settle(page)
    return {"status": reply.status if reply else 0, "at": url_shape(page.url), "opened": opened}


@contextlib.contextmanager
def app_page(app: App, version: str):
    with RUNNING, sync_playwright() as p, instance(app, version, load_seed(app)) as inst:
        browser = p.chromium.launch()
        with open_session(browser, inst.base_url, log_in(browser, inst)) as session:
            session.page.set_default_timeout(15_000)
            yield session.page
        browser.close()


def names(app: App) -> str:
    out = [f"===== {app.name} {app.base}"]
    with app_page(app, app.base) as page:
        for path in app.pages:
            info = visit(page, path)
            found = candidates(page)[0]
            out.append(f"--- {path} -> {info['status']} {info['at']} ({len(found)})")
            out.append(" | ".join(dict.fromkeys(f"{c['role']}:{c['name'][:32] or '?'}" for c in found)))
    return "\n".join(out)


def kind_of(locator: dict) -> str:
    """named (what a person would write), attribute, or position (a bare path through the page)."""
    if "css" not in locator:
        return "named"
    return "position" if ">" in locator["css"] or "[" not in locator["css"] else "attribute"


def saved_locators(app: App) -> tuple[list[dict], dict]:
    """One locator per control on the base version, each proven to find exactly that control."""
    kept: dict[str, dict] = {}
    pages = {}
    to_find = list(app.planned)
    with app_page(app, app.base) as page:
        for spec in app.pages:
            pages[spec] = visit(page, spec)
            found, handles = candidates(page)
            for element, handle in zip(found, handles):
                if VERSION_TEXT.search(element["name"]):
                    continue
                for locator in (best_locator(element, found), {"css": element["css"]}):
                    hit = locate(page, locator)
                    if hit.count() == 1 and hit.evaluate("(a, b) => a === b", handle):
                        break
                else:
                    continue
                hits = [s for s in to_find if s[1] == spec and s[2] == element["role"]
                        and (element["name"] + " ").startswith(s[3] + " ")]
                to_find = [s for s in to_find if s not in hits]  # each planned step is one control
                planned = sorted({s[0] for s in hits})
                # Menus repeat on every page; the same locator is counted once, where first seen.
                entry = kept.setdefault(json.dumps(locator), {
                    "page": spec, "locator": locator, "kind": kind_of(locator), "element": element,
                    "planned": []})
                entry["planned"] = sorted({*entry["planned"], *planned})
    if to_find:
        raise ValueError(f"planned steps not found on {app.base}: {to_find}")
    return list(kept.values()), pages


def _place(address: str) -> str:
    return address.split("?")[0].rstrip("/")


def try_locators(app: App, version: str, saved: list[dict], base_pages: dict) -> dict:
    """What each saved locator does on another version: ok, gone, ambiguous, or a changed element."""
    readings: list[list[str]] = [[] for _ in saved]
    pages = {}
    with app_page(app, version) as page:
        # Every page is read twice, well apart, because a slow page looks just like a broken one.
        for spec in app.pages * 2:
            here = [i for i, s in enumerate(saved) if s["page"] == spec]
            path, arrow, then = spec.partition(" > ")
            wanted = {base_pages[spec]["at"], *map(url_shape, app.moved.get(path, ()))}
            for address in (path, *app.moved.get(path, ())):
                info = pages[spec] = visit(page, address + arrow + then)
                info["reached"] = ((app.single_page or info["status"] < 400) and info["opened"]
                                   and _place(info["at"]) in map(_place, wanted))
                if info["reached"]:
                    break
            shot = RESULTS / "screens" / app.name / version / (re.sub(r"[^a-z0-9]+", "-", spec.lower()).strip("-") + ".png")
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=shot)
            for i in here:
                hit = locate(page, saved[i]["locator"])
                n = hit.count()
                readings[i].append("page not reached" if not info["reached"] else "gone" if n == 0 else
                               "ambiguous" if n > 1 else
                               resembles(describe(hit), saved[i]["element"]) or "ok")
    # A break must show up in both readings; "ok" once means the locator can work.
    verdicts = ["ok" if "ok" in r else r[0] for r in readings]
    return {"version": version, "verdicts": verdicts, "pages": pages,
            "disagreed": [saved[i]["locator"] for i, r in enumerate(readings) if len(set(r)) > 1]}


def count(app: App) -> str:
    saved, base_pages = saved_locators(app)
    with ThreadPoolExecutor(5) as pool:
        control, *upgrades = pool.map(lambda v: try_locators(app, v, saved, base_pages), (app.base, *app.upgrades))
    noise = [i for i, v in enumerate(control["verdicts"]) if v != "ok"]
    rows = [{"page": s["page"], "kind": s["kind"], "locator": s["locator"], "planned": s["planned"],
             "role": s["element"]["role"], "name": s["element"]["name"],
             "results": {u["version"]: u["verdicts"][i] for u in upgrades}}
            for i, s in enumerate(saved) if i not in noise]
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{app.name}.json").write_text(json.dumps({
        "app": app.name, "base": app.base, "saved": len(saved),
        "dropped_as_noise": [saved[i]["locator"] for i in noise],
        "readings_disagreed": {u["version"]: u["disagreed"] for u in upgrades},
        "pages": {"base": base_pages, **{u["version"]: u["pages"] for u in upgrades}}, "locators": rows,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return report(app)


def broken(verdict: str) -> bool:
    """Finds nothing, several things, or a differently named control.

    A changed link or tag is counted apart: it is often still the right control, so a person must
    label it before it counts as a break (spec section 5.8).
    """
    return verdict in ("gone", "ambiguous") or verdict.startswith("now named")


def report(app: App) -> str:
    data = json.loads((RESULTS / f"{app.name}.json").read_text(encoding="utf-8"))
    rows = data["locators"]
    out = [f"\n{app.name} from {app.base}: {len(rows)} locators, {len(data['dropped_as_noise'])} dropped as noise",
           f"  locators whose two readings disagreed: "
           f"{', '.join(f'{v} {len(x)}' for v, x in data['readings_disagreed'].items() if x) or 'none'}",
           f"  {'upgrade':<9}{'named':>13}{'attribute':>12}{'position':>12}{'to label':>10}{'planned steps':>15}  pages not reached"]
    for v in app.upgrades:
        def share(some: list[dict]) -> str:
            got = [r["results"][v] for r in some if r["results"][v] != "page not reached"]
            return f"{sum(map(broken, got))}/{len(got)}"
        cells = [share([r for r in rows if r["kind"] == k]) for k in ("named", "attribute", "position")]
        label = sum(not broken(x) and x not in ("ok", "page not reached") for x in (r["results"][v] for r in rows))
        lost = [p for p, i in data["pages"][v].items() if not i["reached"]]
        out.append(f"  {v:<9}{cells[0]:>13}{cells[1]:>12}{cells[2]:>12}{label:>10}"
                   f"{share([r for r in rows if r['planned']]):>15}  {', '.join(lost) or '-'}")
    return "\n".join(out)


if __name__ == "__main__":
    commands = {"seed": seed, "names": names, "count": count, "report": report}
    if len(sys.argv) < 2 or sys.argv[1] not in commands or set(sys.argv[2:]) - APPS.keys():
        sys.exit(__doc__)
    chosen = [APPS[n] for n in sys.argv[2:] or APPS]

    def attempt(app: App) -> tuple[bool, str]:
        try:
            return True, commands[sys.argv[1]](app)
        except Exception as e:  # report every app rather than hiding the rest behind the first failure
            return False, f"{app.name:<9} FAILED: {type(e).__name__}: {e}"

    with ThreadPoolExecutor(4) as pool:
        done = list(pool.map(attempt, chosen))
    print("\n".join(text for _, text in done))
    sys.exit(not all(ok for ok, _ in done))
