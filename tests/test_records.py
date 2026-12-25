"""The published records must be enough to rebuild the results, and hold nothing private."""
import json
import lzma

import pytest

from bench.cases import load
from bench.propose_all import stored
from bench.records import RECORDS, blanked, unpack


@pytest.fixture(scope="module")
def names():
    return {f.name.removesuffix(".jsonl.xz"): {json.loads(line)["file"] for line in lzma.open(f, "rt", encoding="utf-8")}
            for f in RECORDS.glob("*.xz")}


@pytest.mark.parametrize("which", ["dev", "dev-d", "test", "test-d"])
def test_every_case_and_answer_has_its_record(names, which):
    left_out = set(json.loads((RECORDS.parent / "table-test.json").read_text(encoding="utf-8"))["left_out"])
    for case in load(which):
        assert f"{case.key}.json" in names["snapshots"]
        for system in ("rules", "matcher", "vlm", "stagehand"):
            i = stored(system, which)[case.id]["index"]
            assert i is None or case.id in left_out or f"{case.key}--{i}.json" in names["logs"]


def test_blanking_keeps_the_text_the_same_shape():
    assert blanked("/task/1?csrf_token=" + "a1" * 32) == "/task/1?csrf_token=" + "0" * 64
    assert blanked("by Ann <ann@some.site.com>, amber@example.test") == "by Ann <someone@example.org>, amber@example.test"


def test_a_record_cannot_be_written_outside_its_folder(tmp_path, monkeypatch):
    monkeypatch.setattr("bench.records.RECORDS", tmp_path)
    (tmp_path / "x.jsonl.xz").write_bytes(lzma.compress(b'{"file": "../../out.json", "data": 1}'))
    unpack("x", tmp_path / "in")
    assert [p.name for p in (tmp_path / "in").iterdir()] == ["out.json"]
