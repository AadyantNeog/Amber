"""Step 5: train the matcher.

python -m matcher.train trees            simple comparisons only, saved to amber/match.pkl
python -m matcher.train cross            the same plus a small text model that reads both elements

Everything is learned from the eight training apps. The second stage, which turns scores into a
confidence, is fitted on apps the first stage had not seen, as it will be used on unseen apps.
"""
from __future__ import annotations

import gzip
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from amber.match import MODEL, Matcher, clarity, table
from matcher.pages import FOLDER
from matcher.real import examples as real_examples

FOLDS = (("redmine", "memos"), ("grafana", "nodered"), ("wallabag", "gotify"), ("freshrss", "linkding"))


def load() -> list[dict]:
    with gzip.open(FOLDER / "examples.jsonl.gz", "rt", encoding="utf-8") as f:
        made = [json.loads(line) for line in f]
    return [e for e in [*made, *real_examples()] if e["now"]]


def fill(e: dict) -> dict:
    return {**{k: "" for k in ("name", "text", "href", "css", "role", "tag")}, **e}


def one_table(e: dict) -> np.ndarray:
    return table(fill(e["was"]), [fill(c) for c in e["now"]])


def tables(examples: list[dict]) -> list[np.ndarray]:
    with ProcessPoolExecutor(8) as pool:
        return list(pool.map(one_table, examples, chunksize=64))


def labels(e: dict) -> np.ndarray:
    y = np.zeros(len(e["now"]))
    y[e["right"]] = 1
    return y


def ranker(rows: list[np.ndarray], ys: list[np.ndarray]) -> HistGradientBoostingClassifier:
    x, y = np.concatenate(rows), np.concatenate(ys)
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=40,
                                           l2_regularization=1.0, early_stopping=False, random_state=0)
    return model.fit(x, y)


def fit(examples: list[dict], rows: list[np.ndarray]) -> dict:
    """Both stages. The second learns from predictions on apps the first stage did not train on."""
    ys = [labels(e) for e in examples]
    seen, right = [], []
    for held in FOLDS:
        inside = [i for i, e in enumerate(examples) if e["app"] not in held]
        outside = [i for i, e in enumerate(examples) if e["app"] in held]
        model = ranker([rows[i] for i in inside], [ys[i] for i in inside])
        flat = model.predict_proba(np.concatenate([rows[i] for i in outside]))[:, 1]
        at = hit = 0
        for i in outside:
            scores = flat[at:at + len(rows[i])]
            at += len(rows[i])
            best = int(scores.argmax())
            seen.append(clarity(scores, rows[i]))
            right.append(bool(ys[i][best]))
            hit += right[-1]
        solvable = sum(bool(examples[i]["right"]) for i in outside)
        print(f"  unseen {' and '.join(held):<22} finds {hit / solvable:.1%} of {solvable} solvable")
    seen_x, right_y = np.array(seen), np.array(right)
    sure = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=60,
                                          l2_regularization=5.0, random_state=0).fit(seen_x, right_y)
    return {"rank": ranker(rows, ys), "sure": sure}


def check(matcher: Matcher, which: str = "dev") -> dict:
    """Answers for the captured development pages, with a summary."""
    from bench.cases import load as cases
    from bench.propose_all import as_step
    from bench.snapshot import saved
    answers = {}
    for c in cases(which):
        snap = saved(c)
        p = matcher.propose(as_step(snap), snap["candidates"])
        answers[c.id] = {"index": p.index, "confidence": round(p.confidence, 4), "seconds": 0.0,
                         "picked": snap["candidates"][p.index]["name"][:80]}
    return answers


def summary(answers: dict, which: str = "dev") -> None:
    from collections import defaultdict
    from bench.cases import load as cases
    from bench.snapshot import saved
    some = [(c, answers[c.id], answers[c.id]["index"] in saved(c)["right"]) for c in cases(which)]
    solvable = sum(c.answer_exists for c, _, _ in some)
    print(f"{which}: best candidate right in {sum(r for _, _, r in some)} of {solvable} solvable")
    kinds = defaultdict(lambda: [0, 0])
    for c, _, r in some:
        kinds[c.kind][0] += r
        kinds[c.kind][1] += 1
    print("  ", {k: f"{a}/{b}" for k, (a, b) in kinds.items()})
    for cut in (0.5, 0.7, 0.8, 0.9, 0.95, 0.98):
        kept = [r for _, a, r in some if a["confidence"] >= cut]
        print(f"   sure at {cut}: {len(kept)} of {len(some)}, {sum(kept)} right, {len(kept) - sum(kept)} wrong")


def main(command: str, name: str = "trees") -> int:
    from bench.propose_all import store
    if command == "trees":
        examples = load()
        print(f"{len(examples)} examples, {sum(len(e['now']) for e in examples)} candidates")
        rows = tables(examples)
        with open(FOLDER / "tables.pkl", "wb") as f:
            pickle.dump(rows, f)
        MODEL.write_bytes(pickle.dumps(fit(examples, rows)))
        answers = check(Matcher())
        store("matcher", "dev", answers, "gradient-boosted trees on simple comparisons")
        summary(answers)
        print(f"  model {MODEL.stat().st_size / 1e6:.1f} MB")
    if command == "cross":
        from matcher.cross import Reader
        examples = load()
        with open(FOLDER / "tables.pkl", "rb") as f:
            rows = pickle.load(f)
        # Each half of the apps is read by a model that did not learn from it, so that the trees see
        # reading scores of the quality they will get on a new app.
        halves = (FOLDS[0] + FOLDS[2], FOLDS[1] + FOLDS[3])
        read: list = [None] * len(examples)
        for held in halves:
            reader = Reader().train([e for e in examples if e["app"] not in held])
            outside = [i for i, e in enumerate(examples) if e["app"] in held]
            for i, scores in zip(outside, reader.many([(examples[i]["was"], examples[i]["now"]) for i in outside])):
                read[i] = scores
            hit = sum(bool(examples[i]["right"]) and int(read[i][:, 0].argmax()) in examples[i]["right"] for i in outside)
            print(f"  reader alone on unseen {', '.join(held)}: {hit / sum(bool(examples[i]['right']) for i in outside):.1%}", flush=True)
        model = fit(examples, [np.column_stack([r, s]) for r, s in zip(rows, read)])
        reader = Reader().train(list(examples))
        reader.save(FOLDER / "reader")
        (FOLDER / "cross.pkl").write_bytes(pickle.dumps(model))
        answers = check(Matcher({**model, "reader": reader}))
        store("cross", "dev", answers, "the same trees plus a tuned 22M-parameter cross-encoder")
        summary(answers)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
