"""How the checks treat right and wrong repairs, on development runs only.

python -m bench.tune_checks
"""
from __future__ import annotations

from collections import Counter

from bench import upgrades
from bench.cases import load
from bench.observe import log_path
from bench.propose_all import stored
from bench.score import checked, effect
from bench.snapshot import FOLDER, saved


def tries() -> list[tuple[str, object, int]]:
    out = [("real upgrades", c, i) for c in upgrades.cases() if (FOLDER / f"{c.key}.json").exists() for i in saved(c)["tries"]]
    answers = [stored(n, "dev") for n in ("rules", "vlm", "stagehand", "matcher", "cross")]
    out += [("generated", c, i) for c in load("dev") for i in {a[c.id]["index"] for a in answers if c.id in a} - {None}]
    return [(k, c, i) for k, c, i in out if log_path(c, i).exists()]


def main() -> None:
    table, refused, passed = Counter(), Counter(), []
    for kind, case, i in tries():
        named, _, detour = effect(case, i)
        good = named == "correct repair"
        why = checked(case, i)
        table[(kind, "good" if good else "detour" if detour else "bad", "refused" if why else "accepted")] += 1
        if good and why:
            refused[f"{kind}: {case.app} {case.version} {why[:110]}"] += 1
        if not good and not why:
            passed.append(f"{case.id} -> {saved(case)['candidates'][i]['name'][:40]!r}" + (" (detour)" if detour else ""))
    for kind in ("real upgrades", "generated"):
        g, b, d = (table[(kind, x, "accepted")] for x in ("good", "bad", "detour"))
        print(f"{kind}: accepts {g} of {g + table[(kind, 'good', 'refused')]} good repairs, {b} of {b + table[(kind, 'bad', 'refused')]} "
              f"bad ones and {d} of {d + table[(kind, 'detour', 'refused')]} detours")
    print("good but refused:")
    for why, n in refused.most_common(20):
        print(f"  {n} {why}")
    print("wrong but accepted:")
    for p in passed[:40]:
        print("  ", p)


if __name__ == "__main__":
    main()
