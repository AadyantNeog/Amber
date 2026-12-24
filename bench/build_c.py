"""Set C: controls whose saved locator breaks across a real release, matched to the new page by hand.

python -m bench.build_c find [app ...]   find the breaks, with both pages' controls and screenshots
python -m bench.build_c shoot            take the pictures for the labelling page again
python -m bench.build_c pick             choose the sample (random, fixed seed) before anything is labelled
python -m bench.build_c dev              the same for Gitea, a development app: find, pick and list
python -m bench.build_c list             print the sample for labelling
python -m bench.build_c save             join the labels and save the set

No workflow is run. Only locators a person would write are used (name, id or name attribute), because
bare positions break up to 100% of the time.
"""
from __future__ import annotations

import json
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from amber.dom import HELPERS, candidates, locate
from bench.apps.catalog import APPS, ELEMENT_ONLY
from bench.build_a import SETS
from bench.labels_c import DROPPED, LABELS, UNLISTED
from bench.drift import _place, app_page, broken, saved_locators, url_shape, visit

WORK = Path(__file__).resolve().parents[1] / ".cache" / "set-c"
USED = {n: a for n, a in {**APPS, **ELEMENT_ONLY}.items() if n not in ("kanboard", "gitea")}
SIZE, PER_APP, PER_PAGE = 160, 45, 8  # spec section 5.6


def shot_name(app: str, version: str, page: str) -> str:
    return f"{app}-{version}-" + re.sub(r"[^a-z0-9]+", "-", page.lower()).strip("-")


PLACES = """(helpers) => { const h = eval(`(${helpers})`)();
  // Could a person see it? Closed menus and off-page toolbars are in the page but not on the screen.
  const onScreen = (e) => { const r = e.getBoundingClientRect();
    if (r.right <= 0 || r.bottom + scrollY <= 0 || r.width < 2 || r.height < 2) return false;
    if (!e.checkVisibility({opacityProperty: true, visibilityProperty: true})) return false;
    for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
      if (getComputedStyle(p).overflow === 'visible') continue;
      const q = p.getBoundingClientRect();
      if (q.width < 2 || q.height < 2) return false; }
    return true; };
  return h.elements().map((e) => { let shown = e, r = e.getBoundingClientRect();
    if (r.width < 14 || r.height < 14 || !onScreen(e)) {  // a styled checkbox hides the real one behind its label
      const label = e.closest('label') || e.labels?.[0] || (/^(checkbox|radio)$/.test(e.type) ? e.parentElement : null);
      if (label && onScreen(label)) { shown = label; r = label.getBoundingClientRect(); } }
    const d = h.describe(e);
    return {role: d.role, name: d.name, css: d.css, visible: onScreen(shown),
      box: [r.x + scrollX, r.y + scrollY, r.width, r.height].map(Math.round)}; }); }"""


def _shoot(page, name: str) -> None:
    (WORK / "shots").mkdir(parents=True, exist_ok=True)
    if name.startswith("nextcloud"):  # its welcome window covers everything
        page.add_style_tag(content="#firstrunwizard, .modal-mask { display: none !important }")
    # Some apps scroll inside a panel, so a full-page picture still misses what is below. Making the
    # window tall enough shows everything at the same positions.
    lowest = max((c["box"][1] + c["box"][3] for c in candidates(page)[0]), default=0)
    if lowest > page.evaluate("document.documentElement.scrollHeight"):
        page.set_viewport_size({"width": 1280, "height": min(lowest + 60, 6000)})
        page.wait_for_timeout(600)
    page.screenshot(path=WORK / "shots" / f"{name}.jpg", type="jpeg", quality=60, full_page=True)
    # Measured in the same window as the picture: a taller one moves pop-ups that sit in the middle.
    (WORK / "shots" / f"{name}.json").write_text(json.dumps(page.evaluate(PLACES, HELPERS)), encoding="utf-8")
    page.set_viewport_size({"width": 1280, "height": 900})


def find(app_name: str) -> str:
    app = {**USED, "gitea": APPS["gitea"]}[app_name]
    # The base pages are read twice: once to save locators, once as a control and for screenshots.
    saved, base_pages = saved_locators(app)
    saved = [s for s in saved if s["kind"] != "position"]
    out, steady = [], set()
    with app_page(app, app.base) as page:
        for spec in app.pages:
            visit(page, spec)
            _shoot(page, shot_name(app.name, app.base, spec))
            steady |= {i for i, s in enumerate(saved) if s["page"] == spec and locate(page, s["locator"]).count() == 1}
    for version in app.chosen:
        with app_page(app, version) as page:
            for spec in app.pages:
                here = [i for i in steady if saved[i]["page"] == spec]
                path, arrow, then = spec.partition(" > ")
                wanted = {_place(x) for x in (base_pages[spec]["at"], *map(url_shape, app.moved.get(path, ())))}
                for address in (path, *app.moved.get(path, ())):
                    info = visit(page, address + arrow + then)
                    if info["opened"] and _place(info["at"]) in wanted:
                        break
                else:
                    continue
                gone = [i for i in here if locate(page, saved[i]["locator"]).count() != 1]
                if gone:  # look again, well after the first time, so that a slow page is not a break
                    info = visit(page, address + arrow + then)
                    gone = [i for i in gone if locate(page, saved[i]["locator"]).count() != 1]
                if not gone:
                    continue
                _shoot(page, shot_name(app.name, version, spec))
                out.append({"app": app.name, "base": app.base, "version": version, "page": spec,
                            "old_controls": [saved[i]["element"] for i in range(len(saved)) if saved[i]["page"] == spec],
                            "new_controls": candidates(page)[0],
                            "broken": [{"locator": saved[i]["locator"], "element": saved[i]["element"]} for i in sorted(gone)]})
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / f"{app.name}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return f"{app.name}: {len(steady)} locators on {len(app.pages)} pages, " + ", ".join(
        f"{v} breaks {sum(len(p['broken']) for p in out if p['version'] == v)}" for v in app.chosen)


def shoot(job: tuple[str, str]) -> str:
    """Take the sample's pictures again."""
    name, version = job
    app = USED[name]
    wanted = sorted({c["page"] for c in json.loads((SETS / "c-sample.json").read_text(encoding="utf-8"))
                     if c["app"] == name and version in (c["base"], c["version"])})
    with app_page(app, version) as page:
        for spec in wanted:
            path, arrow, then = spec.partition(" > ")
            info = visit(page, spec)
            if version != app.base and path in app.moved and _place(info["at"]) != _place(url_shape(path)):
                visit(page, app.moved[path][0] + arrow + then)
            page.wait_for_timeout(1000)
            _shoot(page, shot_name(name, version, spec))
    return f"{name} {version}: {len(wanted)} pictures"


def pick(names: tuple = tuple(USED), size: int = SIZE, per_app: int = PER_APP, file: str = "c-sample.json") -> str:
    rng = random.Random(20261224)
    pool: dict[str, list] = {}
    for name in names:
        by_control: dict[str, list] = defaultdict(list)
        for p in json.loads((WORK / f"{name}.json").read_text(encoding="utf-8")):
            for b in p["broken"]:
                by_control[json.dumps([p["page"], b["locator"]])].append((p, b))
        # One control counts once: if several releases break it, take one of them at random.
        chosen, room = [], Counter()
        for key in rng.sample(sorted(by_control), len(by_control)):
            p, b = rng.choice(by_control[key])
            if room[(p["page"], p["version"])] < PER_PAGE:
                room[(p["page"], p["version"])] += 1
                chosen.append({"id": f"{name}/{p['version']}/{len(chosen):03d}", "app": name, "base": p["base"],
                               "version": p["version"], "page": p["page"], **b})
        pool[name] = chosen
    sample: list = []
    while len(sample) < size and any(pool.values()):  # one from each app in turn, so no app dominates
        for name in pool:
            if pool[name] and sum(c["app"] == name for c in sample) < per_app and len(sample) < size:
                sample.append(pool[name].pop(0))
        if all(not pool[n] or sum(c["app"] == n for c in sample) >= per_app for n in pool):
            break
    (SETS / file).write_text(json.dumps(sample, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return f"picked {len(sample)}: {dict(Counter(c['app'] for c in sample))}"


def listing(file: str = "c-sample.json", names: tuple = tuple(USED)) -> str:
    """The sample grouped by page: each broken control, then the new page's controls that were not
    there before, and older ones that share a word with a broken control. Menus are shown when relevant."""
    sample = json.loads((SETS / file).read_text(encoding="utf-8"))
    pages = {(p["app"], p["version"], p["page"]): p for n in names
             for p in json.loads((WORK / f"{n}.json").read_text(encoding="utf-8"))}
    groups: dict[tuple, list] = defaultdict(list)
    for c in sample:
        groups[(c["app"], c["version"], c["page"])].append(c)
    menus = Counter((p["app"], p["version"], c["role"], c["name"]) for p in pages.values()
                    for c in {(c["role"], c["name"]): c for c in p["new_controls"]}.values())
    out = []
    for key, cases in sorted(groups.items()):
        page = pages[key]
        before = {(c["role"], c["name"]) for c in page["old_controls"]}
        words = {w for c in cases for w in re.findall(r"[a-z]{3,}", c["element"]["name"].lower())}
        out.append(f"\n## {' '.join(key)}")
        for c in cases:
            e = c["element"]
            out.append(f"{c['id'].split('/')[-1]} {e['role']}:{e['name'][:60]}" + (f" ->{url_shape(e['href'])[:50]}" if e["href"] else "")
                       + (f" #{e['id'] or e['name_attr']}" if "css" in c["locator"] else "") + f" under “{e['heading'][:30]}”")
        shown = []
        for n, c in enumerate(page["new_controls"]):
            fresh = (c["role"], c["name"]) not in before
            menu = menus[(page["app"], page["version"], c["role"], c["name"])] >= 4
            if fresh and not menu or words & set(re.findall(r"[a-z]{3,}", c["name"].lower())):
                shown.append(f"{n}{'' if fresh else '='}{c['role'][:4]}:{c['name'][:38] or '?' + (c['id'] or c['cls'])[:16]}" + (f">{url_shape(c['href'])[-24:]}" if len(c["href"]) > 1 else ""))
        out.append("   NEW " + " | ".join(shown))
    return "\n".join(out)


def save() -> str:
    sample = json.loads((SETS / "c-sample.json").read_text(encoding="utf-8"))
    pages = {(p["app"], p["version"], p["page"]): p for n in USED
             for p in json.loads((WORK / f"{n}.json").read_text(encoding="utf-8"))}
    cases = []
    for c in sample:
        if c["id"] in DROPPED:
            continue
        release, number = f"{c['app']}/{c['version']}", int(c["id"].rsplit("/", 1)[1])
        controls = pages[(c["app"], c["version"], c["page"])]["new_controls"]
        answers = set(LABELS[release][number])
        # Every other link to the same address is as good an answer.
        going = {controls[i]["href"] for i in answers} - {"", "#"}
        answers |= {i for i, k in enumerate(controls) if k["href"] in going and not k["href"].startswith("javascript")}
        cases.append({**c, "answers": sorted(answers), "unlisted": number in UNLISTED.get(release, ()),
                      "answer_names": [controls[i]["name"] for i in sorted(answers)], "why": "",
                      "confirmed_by": None})
    unused = {f"{r}/{n:03d}" for r, some in LABELS.items() for n in some} - {c["id"] for c in cases} - DROPPED.keys()
    if unused:
        raise ValueError(f"labels for cases that are not in the sample: {sorted(unused)}")
    used = {f"{c['app']}/{c['version']}{c['page']}": pages[(c["app"], c["version"], c["page"])]["new_controls"] for c in cases}
    (SETS / "c.json").write_text(json.dumps({"dropped": DROPPED, "second_labeller": None, "cases": cases, "controls": used},
                                            indent=None, ensure_ascii=False, separators=(",", ":")) + "\n",
                                 encoding="utf-8", newline="\n")
    none = sum(not c["answers"] and not c["unlisted"] for c in cases)
    return (f"set C: {len(cases)} cases {dict(Counter(c['app'] for c in cases))}, {none} with no right answer, "
            f"{sum(c['unlisted'] for c in cases)} where it is not in the list")


if __name__ == "__main__":
    command, names = (sys.argv[1:2] or ["save"])[0], sys.argv[2:]
    if command == "find":
        with ThreadPoolExecutor(3) as pool:
            print("\n".join(pool.map(find, names or USED)))
    elif command == "shoot":
        with ThreadPoolExecutor(5) as pool:
            print("\n".join(pool.map(shoot, [(n, v) for n, a in USED.items() if not names or n in names for v in (a.base, *a.chosen)])))
    elif command == "pick":
        print(pick())
    elif command == "dev":
        print(find("gitea"))
        print(pick(("gitea",), 60, 60, "c-dev-sample.json"))
        print(listing("c-dev-sample.json", ("gitea",)))
    elif command == "list":
        print(listing())
    elif command == "save":
        print(save())
    else:
        sys.exit(__doc__)
