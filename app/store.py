"""What each run found, kept in one small database file so that new items can be told from old ones."""
from __future__ import annotations

import contextlib
import csv
import json
import re
import shutil
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .engine import Report
from .task import MINE, Patch

KEEP_PICTURES = 20  # runs of each task whose pictures are kept
TRUSTED = ("ok", "repaired")
_TABLES = """
create table if not exists runs (id integer primary key, task text, at text, status text, note text, address text,
  seconds real, blocked integer, items text, patches text, input text, pictures text,
  answer text default '');  -- what the person said: approved, dismissed or wrong
create table if not exists items (task text, key text, first_run integer, at text, title text, link text, detail text, file text,
  primary key (task, key));
create table if not exists settings (name text primary key, value text);
"""


def _key(item: dict) -> str:
    return item["link"] or item["title"]


class Store:
    def __init__(self, home: Path | None = None):
        self.home = home or MINE
        self.home.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.executescript(_TABLES)

    @contextlib.contextmanager
    def _open(self):
        db = sqlite3.connect(self.home / "amber.db", timeout=20)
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
            new = [i for i in r.items if _key(i) not in seen]
            run = db.execute("insert into runs (task, at, status, note, address, seconds, blocked, items, patches, input, pictures) "
                             "values (?,?,?,?,?,?,?,?,?,?,?)",
                             (name, datetime.now().isoformat(" ", "seconds"), r.status, r.note, r.address, r.seconds, r.blocked,
                              json.dumps(r.items, ensure_ascii=False), json.dumps([asdict(p) for p in r.patches], ensure_ascii=False),
                              json.dumps(r.values, ensure_ascii=False), json.dumps([f"{folder}/{p}" for p in r.pictures]))).lastrowid
            if r.status in TRUSTED:
                self._see(db, name, run, new)
            old = db.execute("select id, pictures from runs where task = ? and pictures != '[]' order by id desc limit -1 offset ?",
                             (name, KEEP_PICTURES)).fetchall()
            for row in old:
                db.execute("update runs set pictures = '[]' where id = ?", (row["id"],))
        for row in old:
            place = (self.home / "pictures" / json.loads(row["pictures"])[0]).parent
            if place.resolve().is_relative_to((self.home / "pictures").resolve()):
                shutil.rmtree(place, ignore_errors=True)
        return run, new

    @staticmethod
    def _see(db, task: str, run: int, items: list[dict]) -> None:
        now = datetime.now().isoformat(" ", "seconds")
        db.executemany("insert or ignore into items values (?,?,?,?,?,?,?,?)",
                       [(task, _key(i), run, now, i["title"], i["link"], i["detail"], i.get("file", "")) for i in items])

    @staticmethod
    def _whole(row: sqlite3.Row) -> dict:
        out = dict(row)
        for k in ("items", "input", "pictures"):
            out[k] = json.loads(out[k])
        out["patches"] = [Patch(**p) for p in json.loads(out["patches"])]
        return out

    def last(self, task: str) -> dict | None:
        with self._open() as db:
            row = db.execute("select * from runs where task = ? order by id desc limit 1", (task,)).fetchone()
        return self._whole(row) if row else None

    def run(self, number: int) -> dict | None:
        with self._open() as db:
            row = db.execute("select * from runs where id = ?", (number,)).fetchone()
        return self._whole(row) if row else None

    def runs(self, task: str = "", limit: int = 40) -> list[dict]:
        """Past runs, newest first, without their lists."""
        with self._open() as db:
            return [dict(r) for r in db.execute(
                "select id, task, at, status, note, seconds, answer, json_array_length(items) as found from runs "
                "where task = ? or ? = '' order by id desc limit ?", (task, task, limit))]

    def listing(self, task: str) -> tuple[list[dict], dict | None]:
        """The latest list that can be trusted, and its run. Each item says when it was first seen."""
        with self._open() as db:
            row = db.execute("select * from runs where task = ? and answer != 'wrong' and (status in ('ok', 'repaired') or answer = 'approved') "
                             "order by id desc limit 1", (task,)).fetchone()
            first = {r["key"]: (r["first_run"], r["at"]) for r in db.execute("select key, first_run, at from items where task = ?", (task,))}
        if not row:
            return [], None
        run = self._whole(row)
        return [{**i, "first_run": first.get(_key(i), (0, ""))[0], "first_at": first.get(_key(i), (0, ""))[1]} for i in run["items"]], run

    def fresh(self) -> dict[str, list[dict]]:
        """Items first seen since the person last said they had read everything."""
        out: dict[str, list[dict]] = {}
        with self._open() as db:
            for r in db.execute("select * from items where first_run > ? order by first_run desc, rowid", (self.setting("read", 0),)):
                out.setdefault(r["task"], []).append({k: r[k] for k in ("title", "link", "detail", "file", "at")})
        return out

    def answer(self, run: dict, said: str) -> None:
        """What the person says about a run: approved, dismissed or wrong."""
        with self._open() as db:
            db.execute("update runs set answer = ? where id = ?", (said, run["id"]))
            if said == "approved":
                self._see(db, run["task"], run["id"], run["items"])
            elif said == "wrong":  # so that its items count as new if a right run finds them
                db.execute("delete from items where first_run = ?", (run["id"],))

    def forget(self, task: str) -> None:
        with self._open() as db:
            db.execute("delete from runs where task = ?", (task,))
            db.execute("delete from items where task = ?", (task,))

    def setting(self, name: str, default=None):
        with self._open() as db:
            row = db.execute("select value from settings where name = ?", (name,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, name: str, value) -> None:
        with self._open() as db:
            db.execute("insert or replace into settings values (?, ?)", (name, json.dumps(value)))

    def read_all(self) -> None:
        with self._open() as db:
            newest = db.execute("select coalesce(max(id), 0) from runs").fetchone()[0]
        self.set("read", newest)

    def write_csv(self, task: str, items: list[dict]) -> Path:
        path = self.home / "results" / f"{plain_name(task)}.csv"
        path.parent.mkdir(exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:  # the mark lets Excel read accents
            rows = csv.DictWriter(f, ("title", "link", "detail"), extrasaction="ignore")
            rows.writeheader()
            # A cell that starts with one of these would be run as a formula by a spreadsheet.
            rows.writerows({k: ("'" + v if v[:1] in "=+-@" else v) for k, v in i.items()} for i in items)
        return path


def plain_name(text: str) -> str:
    """A name that is safe for a file or folder."""
    return re.sub(r"[^\w=-]+", "_", text).strip("_")[:120] or "unnamed"
