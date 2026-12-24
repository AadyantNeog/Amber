"""Step 4 of the training data: controls that a real upgrade kept, found by an attribute that did not
change. The attribute gives the label and is then hidden, so the matcher cannot simply read it.

These lean easy: a control that kept its id often kept its name as well.
"""
from __future__ import annotations

import json
import random
import re
from collections import defaultdict

from amber.dom import url_shape
from matcher.pages import FOLDER
from matcher.synth import KEEP


def _keys(e: dict) -> list[tuple[str, str]]:
    out = []
    if e["test_id"]:
        out.append(("test_id", e["test_id"]))
    if e["id"] and not re.search(r"\d", e["id"]):
        out.append(("id", e["id"]))
    if e["name_attr"]:
        out.append(("name_attr", e["tag"] + e["name_attr"]))
    if e["href"] and len(url_shape(e["href"])) > 2:
        out.append(("href", url_shape(e["href"])))
    return out


def examples() -> list[dict]:
    pages = json.loads((FOLDER / "pages.json").read_text(encoding="utf-8"))
    by_place = defaultdict(list)
    for p in pages:
        by_place[(p["app"], p["path"])].append(p)
    rng, out = random.Random(5), []
    for (app, path), some in by_place.items():
        if len(some) != 2:
            continue
        old, new = some
        found = [defaultdict(list), defaultdict(list)]
        for side, page in zip(found, (old, new)):
            for i, c in enumerate(page["candidates"]):
                for key in _keys(c):
                    side[key].append(i)
        for key, where in found[0].items():
            if len(where) != 1 or len(found[1].get(key, ())) != 1:
                continue
            hide = key[0]
            was = {k: v for k, v in old["candidates"][where[0]].items() if k in KEEP and v and k != hide}
            now = [{k: v for k, v in c.items() if k in KEEP and v and k != hide} for c in new["candidates"]]
            right = found[1][key][0]
            row = {"app": app, "version": new["version"], "path": path, "kind": "real", "action": "click", "was": was, "now": now, "right": [right]}
            out.append(row)
            if rng.random() < 0.25:  # and the same page with the right control taken away
                out.append({**row, "kind": "real, removed", "now": now[:right] + now[right + 1:], "right": []})
    return out


if __name__ == "__main__":
    from collections import Counter
    e = examples()
    changed = sum(bool(x["right"]) and x["was"].get("name") != x["now"][x["right"][0]].get("name") for x in e)
    print(len(e), "examples from real upgrades,", changed, "with a changed name;", dict(Counter(x["app"] for x in e)))
