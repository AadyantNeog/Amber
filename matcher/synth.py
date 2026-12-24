"""Step 3 of the training data: change the training pages and note where each control went.

python -m matcher.synth [examples per page]     writes .cache/train/examples.jsonl.gz

The same change script as the benchmark is used, but only the kinds the matcher may learn from:
icon-only, menu and reused labels are held out. Other controls on the page change a little too, as
they do in a real redesign.
"""
from __future__ import annotations

import gzip
import json
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import Error

from amber.dom import HELPERS as HELPERS_SOURCE
from bench.changes import HELD_OUT, KINDS, Applied, Case
from matcher.apps import TRAIN
from matcher.pages import FOLDER, jobs, open_page, signed_in
from matcher.wording import FILE

LEARN = [k for k in KINDS if k not in HELD_OUT]
# Kinds that leave no right answer get more weight, so that one example in five has none.
WEIGHTS = {"reword": 3, "attributes": 2, "move": 2, "restructure": 2, "type": 2, "remove": 4, "lookalike": 3}
TYPED = ("{} (2)", "{} new", "* {}", "{} / draft", "My {}", "{}: updated", "{} 12/3", "[{}]")
KEEP = ("tag", "role", "name", "text", "type", "id", "name_attr", "cls", "test_id", "href", "title", "placeholder",
        "heading", "neighbours", "css", "box", "disabled", "editable")

DRIFT = """([changes, css]) => {
  const target = document.querySelector(css);
  for (const [path, to] of changes) {
    const e = document.querySelector(path);
    if (!e || e === target || e.contains(target) || target?.contains(e)) continue;
    if (to === null) { e.style.setProperty('display', 'none', 'important'); continue; }
    const walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n, first = true;
    while ((n = walk.nextNode())) if (n.data.trim()) { n.data = first ? to : ''; first = false; }
    if (e.getAttribute('aria-label')) e.setAttribute('aria-label', to);
    if (e.placeholder) e.placeholder = to;
  }
}"""


def make(page, rng: random.Random, words: dict, was: dict, others: list[dict], where: dict) -> dict | None:
    kind = rng.choices(LEARN, [WEIGHTS[k] for k in LEARN])[0]
    if was["tag"] == "input" and kind in ("type", "lookalike"):
        kind = "reword"
    known = words.get(was["name"])
    if kind in ("reword", "lookalike") and not known:
        return None
    rename = None
    if known and kind != "remove" and (kind in ("reword", "lookalike") or rng.random() < 0.7):
        rename = rng.choice(TYPED).format(was["name"]) if rng.random() < 0.2 else rng.choice(known["same"])
    case = Case("train", where["app"], "", "", kind, rng.choice((0, 1, 2) if kind == "remove" else (0, 1)), ".*",
                {"css": was["css"]}, was["name"], was["role"], rename, None,
                rng.choice(known["other"]) if kind == "lookalike" else None, wrap=rng.random() < 0.3 and kind != "remove")
    applied = Applied(case)
    drift = [(o["css"], None if rng.random() < 0.2 else rng.choice(words[o["name"]]["same"]))
             for o in others if o["name"] in words and rng.random() < 0.15]
    page.evaluate(DRIFT, [drift, was["css"]])
    page.evaluate(applied.script)
    page.evaluate("document.dispatchEvent(new Event('DOMContentLoaded'))")
    found, right, ready = page.evaluate("""([p, helpers]) => {
        const h = eval(`(${helpers})`)(); const els = h.elements(); const ask = window[p];
        const out = [els.map(h.describe), els.map((e, i) => ask(e) ? i : -1).filter((i) => i >= 0), ask(null)];
        ask(undefined); return out; }""", [applied._probe, HELPERS_SOURCE])
    if not ready or bool(right) != case.answer_exists or not found:
        return None
    return {**{k: where[k] for k in ("app", "version", "path")}, "kind": kind, "action": "fill" if was["editable"] else "click",
            "was": {k: was[k] for k in KEEP if was[k]}, "now": [{k: c[k] for k in KEEP if c[k]} for c in found], "right": right}


LOST: Counter = Counter()


def work(job: tuple[str, str, list, int]) -> list[dict]:
    name, version, pages, per_page = job
    rng, words, out = random.Random(f"{name}{version}"), json.loads(FILE.read_text(encoding="utf-8")), []
    with signed_in(TRAIN[name], version) as page:
        for where in pages:
            open_page(page, where["path"])
            page.evaluate("() => { window.__was = document.body.cloneNode(true); }")
            controls = [c for c in where["candidates"] if page.locator(c["css"]).count() == 1]
            for _ in range(per_page if controls else 0):
                was = rng.choice(controls)
                try:
                    if example := make(page, rng, words, was, controls, where):
                        out.append(example)
                    else:
                        LOST["not usable"] += 1
                    page.evaluate("() => { document.body.replaceWith(window.__was.cloneNode(true)); }")
                except Error as e:  # the app moved to another page by itself
                    LOST[e.message.splitlines()[0][:80]] += 1
                    open_page(page, where["path"])
                    page.evaluate("() => { window.__was = document.body.cloneNode(true); }")
    return out


def main(per_page: str = "200") -> int:
    pages = json.loads((FOLDER / "pages.json").read_text(encoding="utf-8"))
    todo = [(n, v, [p for p in pages if (p["app"], p["version"]) == (n, v)], int(per_page)) for n, v in jobs()]
    with ThreadPoolExecutor(4) as pool:
        examples = [e for some in pool.map(work, todo) for e in some]
    with gzip.open(FOLDER / "examples.jsonl.gz", "wt", encoding="utf-8") as f:
        for e in examples:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"{len(examples)} examples, {sum(not e['right'] for e in examples) / len(examples):.0%} with no right answer")
    print("  lost", dict(LOST.most_common(5)))
    print("  kinds", dict(Counter(e["kind"] for e in examples)), "\n  apps", dict(Counter(e["app"] for e in examples)))
    return 0



if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
