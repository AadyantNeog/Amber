"""Compare an app database before and after a run with a hand-written expected change.

The judge shares no code with amber/, and amber/ may not import it (see tests/test_boundary.py).
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

ANY = object()  # the column must change, to any value


@dataclass(frozen=True)
class Change:
    kind: str  # added | removed | updated
    table: str
    row: dict  # for updates, the row before the change
    columns: dict = field(default_factory=dict)  # updates only: column -> (before, after)

    def __str__(self) -> str:
        label = {k: self.row[k] for k in ("id", "title", "name", "event_name") if k in self.row}
        cols = f" {self.columns}" if self.columns else ""
        return f"{self.kind} {self.table} {label}{cols}"


@dataclass(frozen=True)
class Expected:
    kind: str
    table: str
    where: dict
    columns: dict = field(default_factory=dict)  # column -> new value, or ANY
    optional: dict = field(default_factory=dict)  # may change, need not

    def matches(self, c: Change) -> bool:
        if (c.kind, c.table) != (self.kind, self.table):
            return False
        if any(c.row.get(k) != v for k, v in self.where.items()):
            return False
        if self.kind != "updated":
            return True
        if any(not STAMPS.match(k) for k in set(c.columns) - set(self.columns) - set(self.optional)):
            return False
        return all(k in c.columns and (v is ANY or c.columns[k][1] == v)
                   for k, v in self.columns.items())


@dataclass(frozen=True)
class DataVerdict:
    unexpected: list[Change]
    missing: list[Expected]

    @property
    def correct(self) -> bool:
        return not self.unexpected and not self.missing


def _read(path: Path) -> dict[str, dict]:
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        names = [r[0] for r in db.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        return {t: {r["__rowid"]: {k: r[k] for k in r.keys() if k != "__rowid"}
                    for r in db.execute(f'select rowid as __rowid, * from "{t}"')} for t in names}


# Bookkeeping columns: a row whose only change is one of these has not really changed.
STAMPS = re.compile(r"^(updated|updated_unix|updated_at|update_at|date_updated|last_modified|date_modification|last_updated)$")


def _content(row: dict) -> str:
    """A row without its own id or timestamps, for spotting rows deleted and written back unchanged."""
    return repr({k: v for k, v in row.items() if k != "id" and not STAMPS.match(k) and k not in ("created_at", "created")})


def diff(before: Path, after: Path, ignore: dict[str, tuple[str, ...]] | None = None) -> list[Change]:
    """`ignore` maps a table to the columns to skip, or to an empty tuple to skip the whole table."""
    ignore = ignore or {}
    ignore_tables = {t for t, cols in ignore.items() if not cols}
    a, b = _read(before), _read(after)
    out: list[Change] = []
    for table in sorted((a.keys() | b.keys()) - ignore_tables):
        old, new = a.get(table, {}), b.get(table, {})
        gone = [old[i] for i in sorted(old.keys() - new.keys())]
        for row in (new[i] for i in sorted(new.keys() - old.keys())):
            twin = next((g for g in gone if _content(g) == _content(row)), None)
            if twin is None:
                out.append(Change("added", table, row))
            else:
                gone.remove(twin)
        out += [Change("removed", table, row) for row in gone]
        for i in old.keys() & new.keys():
            cols = {k: (old[i].get(k), new[i][k]) for k in new[i] if old[i].get(k) != new[i][k]}
            cols = {k: v for k, v in cols.items() if k not in ignore.get(table, ())}
            if any(not STAMPS.match(k) for k in cols):
                out.append(Change("updated", table, old[i], cols))
    return out


def judge(changes: list[Change], expected: list[Expected], allowed: list[Expected] = ()) -> DataVerdict:
    """Each expected change must happen exactly once. Allowed ones may happen. Nothing else may."""
    left = [c for c in changes if not any(a.matches(c) for a in allowed)]
    missing = []
    for want in expected:
        hit = next((c for c in left if want.matches(c)), None)
        if hit is None:
            missing.append(want)
        else:
            left.remove(hit)
    return DataVerdict(unexpected=left, missing=missing)
