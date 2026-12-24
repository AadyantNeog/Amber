"""python -m bench.drift_summary   turn the break counts into the numbers the test plan needs.

"Distinct" counts a control once however many versions break it, because the same missing button in
four versions is not four independent pieces of evidence.
"""
from __future__ import annotations

import json

from bench.apps.catalog import APPS
from bench.drift import RESULTS, broken

PLANNED_STEPS = 54  # nine test workflows of about six steps (spec section 5.6)
TEST_APPS = ("vikunja", "mealie")


def summarise() -> dict:
    out: dict = {"apps": {}}
    planned_total = cases = distinct = 0
    for name, app in APPS.items():
        rows = json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))["locators"]
        named = [r for r in rows if r["kind"] == "named"]
        planned = [r for r in rows if r["planned"]]
        seen_named: set[int] = set()
        seen_planned: set[int] = set()
        versions = {}
        for v in app.upgrades:
            now_named = {i for i, r in enumerate(named) if broken(r["results"][v])}
            now_planned = {i for i, r in enumerate(planned) if broken(r["results"][v])}
            versions[v] = {
                "named_broken": len(now_named), "new_named": len(now_named - seen_named),
                "planned_broken": len(now_planned), "new_planned": len(now_planned - seen_planned),
                "wrong_control": sum(r["results"][v].startswith("now named") for r in rows),
                "to_label": sum(not broken(r["results"][v]) and r["results"][v] not in ("ok", "page not reached")
                                for r in rows)}
            seen_named |= now_named
            seen_planned |= now_planned
        out["apps"][name] = {"named": len(named), "distinct_named_broken": len(seen_named),
                             "planned": len(planned), "distinct_planned_broken": len(seen_planned),
                             "upgrades": versions}
        if name in TEST_APPS:
            planned_total += len(planned)
            cases += sum(v["planned_broken"] for v in versions.values())
            distinct += len(seen_planned)
    scale = PLANNED_STEPS / planned_total
    out["set_b"] = {"planned_steps_checked": planned_total, "broken_cases": cases, "distinct_controls": distinct,
                    "estimated_cases_at_54_steps": round(cases * scale),
                    "estimated_distinct_at_54_steps": round(distinct * scale)}
    return out


if __name__ == "__main__":
    result = summarise()
    (RESULTS / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, a in result["apps"].items():
        print(f"\n{name}: {a['distinct_named_broken']} of {a['named']} named locators break somewhere; "
              f"planned steps {a['distinct_planned_broken']} of {a['planned']}")
        for v, x in a["upgrades"].items():
            print(f"  {v:<9} named {x['named_broken']:>3} (new {x['new_named']:>2})   planned {x['planned_broken']:>2} "
                  f"(new {x['new_planned']})   wrong control {x['wrong_control']:>2}   to label {x['to_label']:>2}")
    print("\nset B:", result["set_b"])
