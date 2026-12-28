"""Break the example tasks on the real sites, one generated change at a time, and see what the app does.

python -m bench.live_changes     writes results/live-changes.json. Slow on purpose: sites are visited politely.

The change is made inside our own browser, so the site is not affected. "Right" means that the run
collected what an unchanged run collected minutes earlier. The one outcome that must not happen is a
wrong list reported as fine. None of these sites was used to build or train anything.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import sync_playwright

from app.engine import run_patiently
from app.rules import read as read_rules
from app.task import EXAMPLES, read
from bench import changes
from bench.report import RESULTS

# Written before any of these runs, like bench/wording.py.
changes.REWORDINGS.update({
    "new": ("latest", "today's papers"), "Trending Papers": ("Popular papers", "Hot this week"), "Search": ("Find a role", "Keywords"),
    "Filter by Work type: All": ("Job type", "Any commitment"), "Internship": ("Interns", "Student roles"), "Employment": ("Job type", "Contract kind"),
})
changes.DECOYS.update({
    "new": ("new submissions guide", "renew"), "Trending Papers": ("Trending Models", "Submit a paper"),
    "Filter by Work type: All": ("Filter by Team: All", "Clear all filters"), "Internship": ("Internship alumni", "Fellowship"),
})
STEPS = ("arxiv-machine-learning", "trending-papers", "greenhouse-internships", "lever-internships", "ashby-internships")


def one_task(name: str) -> list[dict]:
    task, out = read(EXAMPLES / f"{name}.yaml"), []
    rules = read_rules(task.site)
    cases = [c for c in changes.cases_for(task.workflow) if c.variant == 0 or (c.kind == "remove" and c.variant == 2)]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        plain = run_patiently(browser, task, rules=rules)
        wanted = {i["link"] for i in plain.items}
        if plain.status != "ok" or not wanted:
            return [{"case": name, "outcome": "not tested", "note": f"the unchanged run said {plain.status}: {plain.note}"}]
        for c in cases:
            r = run_patiently(browser, task, rules=rules, script=changes.Applied(c).script)
            got = {i["link"] for i in r.items}
            right = len(got & wanted) >= 0.9 * len(got | wanted) if got else False
            said = {"ok": "fine", "repaired": "fine", "check": "asked", "failed": "stopped"}[r.status]
            outcome = "stopped" if said == "stopped" else f"{'right' if right else 'WRONG'} list, {'said it was fine' if said == 'fine' else 'asked a person'}"
            out.append({"case": f"{name}/{c.step}/{c.kind}-{c.variant}", "kind": c.kind, "answer_exists": c.answer_exists, "status": r.status,
                        "outcome": outcome, "note": r.note[:300], "seconds": r.seconds})
        browser.close()
    return out


def main() -> int:
    with ThreadPoolExecutor(3) as pool:
        rows = [r for part in pool.map(one_task, STEPS) for r in part]
    (RESULTS / "live-changes.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for exists, title in ((True, "the right control was still there"), (False, "it was gone, so stopping is right")):
        some = [r for r in rows if r.get("answer_exists") is exists]
        print(f"{title} ({len(some)}): {dict(Counter(r['outcome'] for r in some))}")
    for r in rows:
        print(f"  {r['case']:<62}{r['outcome']:<34}{r['note'][:150]}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
