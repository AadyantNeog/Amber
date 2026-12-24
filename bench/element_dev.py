"""Real Gitea breaks matched by hand: the only check, before the final test, of how proposers do on
changes that no generator made.

python -m bench.element_dev     asks every proposer and prints the results
"""
from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace

from bench.build_a import SETS
from bench.build_c import WORK, shot_name

# {case: positions of right controls on the new page}; an empty list means none does the same thing.
LABELS = {
    "1.22.3": {16: ["Add '{filename}'"], 13: ["Make repository private"]},
    "1.24.7": {8: ["Code"], 14: [], 17: [], 1: ["Editor content"], 26: []},
    "28.5.0": {7: ["Search repos…"], 0: [], 6: ["Go to file"], 10: ["Watching"], 23: ["README.md"], 25: [], 27: ["1 Watchers"],
               3: ["Check/Uncheck: Order firewood"], 5: ["Check/Uncheck: Paint the fence"], 15: ["Check/Uncheck: Fix the boiler"],
               22: ["Search…"], 24: ["Search…"], 12: ["Add Time"], 11: ["Add heading"], 19: ["Drop files here to upload"],
               2: ["Use External Issue Tracker"], 9: ["Close an issue via a commit made in a non-default branch"],
               18: ["Use Built-In Issue Tracker"], 20: []},
}
UNSURE = {("1.22.3", 21), ("1.24.7", 4)}  # not clear what replaced them, so left out


def cases() -> list[dict]:
    sample = json.loads((SETS / "c-dev-sample.json").read_text(encoding="utf-8"))
    pages = {(p["version"], p["page"]): p for p in json.loads((WORK / "gitea.json").read_text(encoding="utf-8"))}
    out = []
    for c in sample:
        number = int(c["id"].rsplit("/", 1)[1])
        if (c["version"], number) in UNSURE:
            continue
        found = pages[(c["version"], c["page"])]["new_controls"]
        wanted = LABELS[c["version"]][number]
        right = [i for i, k in enumerate(found) if any(k["name"] == w or len(w) > 25 and k["name"].startswith(w) for w in wanted)]
        if c["element"]["name"] == "README.md":
            right = [i for i in right if found[i]["href"] == c["element"]["href"]] or right
        if c["element"]["name"] in ("Search...", "Search"):  # one is the field and one the button
            right = [i for i in right if (found[i]["role"] == "button") == (c["element"]["role"] == "button")]
        going = {found[i]["href"] for i in right} - {"", "#"}
        right = [i for i, k in enumerate(found) if i in right or k["href"] in going]
        assert bool(right) == bool(wanted), (c["id"], wanted)
        out.append({**c, "found": found, "right": right})
    return out


def ask(proposer, some: list[dict]) -> list[tuple[dict, object, bool]]:
    out = []
    for c in some:
        e = c["element"]
        step = SimpleNamespace(action="fill" if e["editable"] and e["tag"] != "select" else "click",
                               target={"fingerprint": {k: v for k, v in e.items() if v}})
        shot = WORK / "shots" / f"{shot_name(c['app'], c['version'], c['page'])}.jpg"
        p = proposer.propose(step, c["found"], shot.read_bytes)
        out.append((c, p, p.index in c["right"]))
    return out


if __name__ == "__main__":
    import pickle
    from amber.match import Matcher
    from amber.propose import Rules
    from amber.vlm import OllamaVlm
    from matcher.pages import FOLDER
    some = cases()
    solvable = sum(bool(c["right"]) for c in some)
    print(f"{len(some)} real Gitea breaks, {solvable} solvable")
    every = {"rules": Rules(0.0), "trees": Matcher(), "vlm": OllamaVlm()}
    if (FOLDER / "cross.pkl").exists():
        from matcher.cross import Reader
        every["cross"] = Matcher({**pickle.loads((FOLDER / "cross.pkl").read_bytes()), "reader": Reader(FOLDER / "reader")})
    for name, proposer in every.items():
        got = ask(proposer, some)
        print(f"{name:<7} right {sum(r for _, _, r in got)} of {solvable};",
              "sure at 0.9:", dict(Counter("right" if r else "wrong" for _, p, r in got if p.confidence >= 0.9)))
        print("     missed:", [(c["element"]["name"][:28], "->", c["found"][p.index]["name"][:28], round(p.confidence, 2)) for c, p, r in got if not r and c["right"]])
