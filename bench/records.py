"""The records behind the results: what was on each broken page, and what each answer did when run.

python -m bench.records     pack .cache into results/records, for committing

Each file is compressed JSON lines, one record a line: {"file": name, "data": contents}. Screenshots
are left out. Only the VLM and Stagehand looked at those, and their answers are in results/answers.
Two things are blanked: one-time form tokens of the throwaway apps, and email addresses of real people,
which appear in the licence texts that Gitea shows. `python -m bench reproduce` shows it changes nothing.
"""
from __future__ import annotations

import json
import lzma
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE, RECORDS = ROOT / ".cache", ROOT / "results" / "records"


def blanked(text: str) -> str:
    text = re.sub(r"(token=)[0-9a-f]{40,}", lambda m: m[1] + "0" * (len(m[0]) - len(m[1])), text)
    return re.sub(r"[\w.+-]+@(?!example\.)[\w-]+(\.[\w-]+)*\.[a-z]{2,}", "someone@example.org", text)


def wanted() -> dict[str, list[Path]]:
    """Only what the results use, not everything that was ever tried."""
    from bench import upgrades
    from bench.cases import load
    keys = {c.key for c in [*upgrades.cases(), *(c for w in ("dev", "dev-d", "test", "test-d") for c in load(w))]}
    logs = {f: sorted(p for p in (CACHE / f).glob("*.json") if p.stem.rpartition("--")[0] in keys) for f in ("logs", "logs-as-frozen")}
    return {"snapshots": sorted(p for p in (CACHE / "snapshots").glob("*.json") if p.stem in keys), **logs,
            "set-c": [CACHE / "set-c" / "gitea.json"]}


def pack(job: tuple[str, list[Path]]) -> str:
    folder, files = job
    lines = [json.dumps({"file": p.name, "data": json.loads(blanked(p.read_text(encoding="utf-8")))}, ensure_ascii=False) for p in files]
    out = RECORDS / f"{folder}.jsonl.xz"
    out.write_bytes(lzma.compress("\n".join(lines).encode("utf-8"), preset=9))
    return f"{folder}: {len(files)} records, {out.stat().st_size // 1024} KB"


def unpack(folder: str, to: Path) -> None:
    to.mkdir(parents=True, exist_ok=True)
    with lzma.open(RECORDS / f"{folder}.jsonl.xz", "rt", encoding="utf-8") as lines:
        for line in lines:
            record = json.loads(line)
            name = Path(record["file"]).name  # never a path out of the folder
            (to / name).write_text(json.dumps(record["data"], ensure_ascii=False), encoding="utf-8")


def main() -> int:
    RECORDS.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as pool:
        print("\n".join(pool.map(pack, wanted().items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
