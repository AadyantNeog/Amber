"""What each run found, kept in one small database file so that new items can be told from old ones."""
from __future__ import annotations

import contextlib
import csv
import json
import re
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .engine import Report
from .task import MINE, Patch

_TABLES = """
create table if not exists runs (id integer primary key, task text, at text, status text, note text, address text,
  seconds real, blocked integer, items text, patches text, input text, pictures text, approved integer default 0);
create table if not exists items (task text, key text, first_run integer, title text, link text, detail text,
  primary key (task, key));
"""


class Store:
    def __init__(self, home: Path | None = None):
        self.home = home or MINE
        self.home.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.executescript(_TABLES)

    @contextlib.contextmanager
    def _open(self):
        db = sqlite3.connect(self.home / "amber.db")
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add(self, r: Report, folder: str = "", name: str = "") -> tuple[int, list[dict]]:
        """Save a run. Returns its number, and the items never seen before.

        Items from a run in doubt are not counted as seen until it is approved. Otherwise a wrong page
        could hide a real new item later. `name` tells apart runs of one task with different values.
        """
        name = name or r.task
        with self._open() as db:
            seen = {row["key"] for row in db.execute("select key from items where task = ?", (name,))}
            new = [i for i in r.items if (i["link"] or i["title"]) not in seen]
            run = db.execute("insert into runs (task, at, status, note, address, seconds, blocked, items, patches, input, pictures) "
                             "values (?,?,?,?,?,?,?,?,?,?,?)",
                             (name, datetime.now().isoformat(" ", "seconds"), r.status, r.note, r.address, r.seconds, r.blocked,
                              json.dumps(r.items, ensure_ascii=False), json.dumps([asdict(p) for p in r.patches], ensure_ascii=False),
                              json.dumps(r.values, ensure_ascii=False), json.dumps([f"{folder}/{p}" for p in r.pictures]))).lastrowid
            if r.status in ("ok", "repaired"):
                self._see(db, name, run, new)
        return run, new

    @staticmethod
    def _see(db, task: str, run: int, items: list[dict]) -> None:
        db.executemany("insert or ignore into items values (?,?,?,?,?,?)",
                       [(task, i["link"] or i["title"], run, i["title"], i["link"], i["detail"]) for i in items])

    def last(self, task: str) -> dict | None:
        with self._open() as db:
            row = db.execute("select * from runs where task = ? order by id desc limit 1", (task,)).fetchone()
        if not row:
            return None
        out = dict(row)
        for k in ("items", "input", "pictures"):
            out[k] = json.loads(out[k])
        out["patches"] = [Patch(**p) for p in json.loads(out["patches"])]
        return out

    def approve(self, run: dict) -> None:
        with self._open() as db:
            db.execute("update runs set approved = 1 where id = ?", (run["id"],))
            self._see(db, run["task"], run["id"], run["items"])

    def write_csv(self, task: str, items: list[dict]) -> Path:
        path = self.home / "results" / f"{re.sub(r'[^\w=-]+', '_', task)}.csv"
        path.parent.mkdir(exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:  # the mark lets Excel read accents
            rows = csv.DictWriter(f, ("title", "link", "detail"))
            rows.writeheader()
            # A cell that starts with one of these would be run as a formula by a spreadsheet.
            rows.writerows({k: ("'" + v if v[:1] in "=+-@" else v) for k, v in i.items()} for i in items)
        return path
