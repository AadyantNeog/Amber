"""Compare an app database before and after a run with a hand-written expected change.

The judge shares no code with amber/, and amber/ may not import it (see tests/test_boundary.py).
"""
from __future__ import annotations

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
        if set(c.columns) - set(self.columns) - set(self.optional):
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


def diff(before: Path, after: Path, ignore_tables: frozenset[str] = frozenset()) -> list[Change]:
    a, b = _read(before), _read(after)
    out: list[Change] = []
    for table in sorted((a.keys() | b.keys()) - ignore_tables):
        old, new = a.get(table, {}), b.get(table, {})
        out += [Change("removed", table, old[i]) for i in old.keys() - new.keys()]
        out += [Change("added", table, new[i]) for i in new.keys() - old.keys()]
        for i in old.keys() & new.keys():
            cols = {k: (old[i].get(k), new[i][k]) for k in new[i] if old[i].get(k) != new[i][k]}
            if cols:
                out.append(Change("updated", table, old[i], cols))
    return out


def judge(changes: list[Change], expected: list[Expected]) -> DataVerdict:
    """Each expected change must happen exactly once, and nothing else may change."""
    left = list(changes)
    missing = []
    for want in expected:
        hit = next((c for c in left if want.matches(c)), None)
        if hit is None:
            missing.append(want)
        else:
            left.remove(hit)
    return DataVerdict(unexpected=left, missing=missing)
