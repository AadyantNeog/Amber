"""Ask each proposer about every captured page, once, and keep the answers.

python -m bench.propose_all NAME [dev]     NAME is rules, matcher or vlm (stagehand: python -m bench.stagehand_run)

Answers are stored by case, proposer and prompt version, so later runs need no model.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from amber.propose import Rules
from bench.cases import load
from bench.snapshot import FOLDER, saved

ANSWERS = Path(__file__).resolve().parents[1] / "results" / "answers"


def as_step(snap: dict):
    return SimpleNamespace(id=snap["step"]["id"], action=snap["step"]["action"], value=snap["step"]["value"],
                           target={"fingerprint": snap["step"]["fingerprint"], "locator": {}})


def store(name: str, which: str, answers: dict, note: str = "") -> Path:
    ANSWERS.mkdir(parents=True, exist_ok=True)
    path = ANSWERS / f"{name}-{which}.json"
    path.write_text(json.dumps({"proposer": name, "note": note, "answers": answers}, indent=0, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def stored(name: str, which: str) -> dict:
    path = ANSWERS / f"{name}-{which}.json"
    return json.loads(path.read_text(encoding="utf-8"))["answers"] if path.exists() else {}


def unload(model: str = "qwen3.5:4b") -> None:
    """The model server keeps every past prompt in memory; dropping the model gives it back."""
    body = json.dumps({"model": model, "keep_alive": 0}).encode()
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate", body), timeout=30).read()


def ask(name: str, which: str) -> str:
    extra: list[dict] = []
    if name == "rules":
        # No cut-off here: the raw score is stored, and cut-offs are applied when results are worked out.
        proposer, note = Rules(cutoff=0.0), "weighted similarity"
    elif name == "matcher":
        from amber.match import Matcher
        proposer, note = Matcher(), "gradient-boosted trees on simple comparisons"
    elif name == "vlm":
        from amber.vlm import PROMPT_VERSION, OllamaVlm
        proposer = OllamaVlm(keep=extra.append)
        note = f"{proposer.model}, prompt {PROMPT_VERSION}"
    else:
        raise ValueError(name)
    answers = stored(name, which)
    for case in load(which):
        if case.id in answers:
            continue
        snap, started = saved(case), time.monotonic()
        args = [as_step(snap), snap["candidates"]]
        if name == "vlm":
            args.append(lambda: (FOLDER / f"{case.key}.png").read_bytes())
        p = proposer.propose(*args)
        answers[case.id] = {"index": p.index, "confidence": round(p.confidence, 4), "seconds": round(time.monotonic() - started, 3),
                            "picked": snap["candidates"][p.index]["name"][:80] if p.index is not None else None,
                            **({"model": extra[-1]} if extra else {})}
        if len(answers) % 50 == 0:
            store(name, which, answers, note)
            if name == "vlm":
                unload()
    store(name, which, answers, note)
    right = none = wrong = 0
    for case in load(which):
        a, r = answers[case.id]["index"], saved(case)["right"]
        right += a in r
        none += a is None
        wrong += a is not None and a not in r
    return f"{name} {which}: {right} right, {wrong} wrong, {none} said none, of {len(answers)}"


if __name__ == "__main__":
    print(ask(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "dev"))
