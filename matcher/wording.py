"""Step 2 of the training data: how each control might be reworded, written by the local model.

python -m matcher.wording     writes matcher/wording.json

The hand-written wordings of the test sets (bench/wording.py) are never shown to it or used here.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from matcher.pages import FOLDER

FILE = Path(__file__).with_name("wording.json")
ASK = """You write interface text. For each numbered label from a web app, give:
- "same": three other labels a redesign might give the SAME control. Same meaning, different words. Short. If the label is a name, a title, a date or a number that a user entered, keep it and add a little around it.
- "other": two labels for a DIFFERENT control that does something else but shares a word with the original.
Answer as JSON."""


def ask(names: list[str]) -> list[dict]:
    one = {"type": "object", "required": ["n", "same", "other"], "properties": {
        "n": {"type": "integer"},
        "same": {"type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "string", "maxLength": 60}},
        "other": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "string", "maxLength": 60}}}}
    body = {"model": "qwen3.5:4b", "stream": False, "think": False, "keep_alive": "10m",
            "format": {"type": "array", "minItems": len(names), "maxItems": len(names), "items": one},
            "options": {"temperature": 0.7, "seed": 1, "num_ctx": 8192},
            "messages": [{"role": "system", "content": ASK},
                         {"role": "user", "content": "\n".join(f"{i}. {n[:80]}" for i, n in enumerate(names))}]}
    request = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=300) as r:
        return json.loads(json.load(r)["message"]["content"])


def main() -> int:
    pages = json.loads((FOLDER / "pages.json").read_text(encoding="utf-8"))
    names = sorted({c["name"] for p in pages for c in p["candidates"] if c["name"]})
    known = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    todo = [n for n in names if n not in known]
    for i in range(0, len(todo), 10):
        batch = todo[i:i + 10]
        try:
            for a in ask(batch):
                if 0 <= a["n"] < len(batch):
                    name = batch[a["n"]]
                    same = [s.strip() for s in a["same"] if s.strip() and s.strip().lower() != name.lower()]
                    other = [s.strip() for s in a["other"] if s.strip() and s.strip().lower() != name.lower()]
                    if same and other:
                        known[name] = {"same": same, "other": other}
        except (ValueError, OSError) as e:
            print(f"batch {i}: {type(e).__name__}: {str(e)[:100]}")
    FILE.write_text(json.dumps(known, indent=0, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(known)} of {len(names)} names reworded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
