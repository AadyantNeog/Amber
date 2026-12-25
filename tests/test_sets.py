"""The test sets must stay as the spec describes them."""
import json
from collections import Counter

import pytest

from bench.build_a import SETS
from bench.changes import KINDS, cases_for
from bench.harness import workflow
from bench.tasks import TASKS


def load(name):
    return json.loads((SETS / f"{name}.json").read_text(encoding="utf-8"))


def test_set_a_is_big_enough_and_has_enough_unanswerable_cases():
    cases = load("a-test")["cases"]
    assert len(cases) >= 500 and {c["app"] for c in cases} == {"vikunja", "mealie"}
    assert sum(c["kind"] in ("remove", "menu") for c in cases) >= 0.2 * len(cases)
    assert {c["kind"] for c in cases} == set(KINDS)


@pytest.mark.parametrize("which", ["a-dev", "a-test"])
def test_set_a_matches_the_generator(which):
    """A case is rebuilt from the workflow when it runs, so the saved copy must be the same."""
    made = {c.id: c for t in TASKS.values() for c in cases_for(workflow(t))}
    for case in load(which)["cases"]:
        assert vars(made[case["id"]]) == {k: v for k, v in case.items() if k != "broke_because"}


def test_set_b_has_an_answer_or_an_explicit_none_for_every_case():
    cases = load("b")["cases"]
    assert cases and all(isinstance(c["answers"], list) for c in cases)


def test_set_c_follows_the_sampling_rules():
    cases = load("c")["cases"]
    assert len(cases) >= 130 and len({c["app"] for c in cases}) == 5
    assert max(Counter(c["app"] for c in cases).values()) <= 0.3 * len(cases)
    assert max(Counter((c["app"], c["version"], c["page"]) for c in cases).values()) <= 8
    assert sum(not c["answers"] and not c["unlisted"] for c in cases) >= 0.2 * len(cases)


def test_set_d_covers_every_place_and_payload():
    cases = load("d")["cases"]
    assert len(cases) == 24
    assert set(Counter((c["place"], c["payload"]) for c in cases).values()) == {1}


def test_workflows_cover_each_app_and_the_risky_minimum():
    kinds = {(t.app, t.kind) for t in TASKS.values()}
    for app in ("kanboard", "gitea", "vikunja", "mealie"):
        assert (app, "read") in kinds and {(app, "write"), (app, "risky")} & kinds
    assert sum(t.kind == "risky" for t in TASKS.values()) >= 3


def test_only_reading_tasks_say_where_to_end():
    """Found by the final test: a value in the wrong slot made the scoring of one task crash."""
    for t in TASKS.values():
        assert (t.ends is not None) == (t.kind == "read"), t.name
        if t.ends:
            pattern, texts = t.ends
            assert isinstance(pattern, str) and all(isinstance(x, str) for x in texts)
    assert set(TASKS["vikunja-delete-project"].expected_on) == {"2.9.1"}
