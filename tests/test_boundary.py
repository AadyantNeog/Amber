"""Amber must not be able to reach the judge, or its own score would mean nothing."""
import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def imports(folder: str) -> set[str]:
    found = set()
    for path in (ROOT / folder).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                found.add(node.module.split(".")[0])
    return found


@pytest.mark.parametrize("folder, banned", [
    # sqlite3 and subprocess would let Amber open the app's database or call Docker directly.
    ("amber", {"judge", "bench", "sqlite3", "subprocess"}),
    ("judge", {"amber", "bench"}),
    ("app", {"judge", "bench", "subprocess"}),
])
def test_does_not_import(folder, banned):
    found = imports(folder)
    assert found, "no imports found, so the check is not looking at anything"
    assert not found & banned
