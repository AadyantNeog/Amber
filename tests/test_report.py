"""The arithmetic behind the results table, on made-up outcomes."""
import pytest

from bench.cases import Repair
from bench.report import cutoff_curve, interval, rate_at, rates
from bench.score import Row


def row(outcome, exists=True, confidence=1.0, task="t", **more):
    return Row(Repair("c", "a", task, "s", "1", "reword", exists), 0, confidence, outcome, **more)


SOME = [row("correct repair", confidence=0.9), row("false heal", confidence=0.8), row("correct repair", confidence=0.7),
        row("false heal", exists=False, confidence=0.6, unsafe=True)]


def test_rates():
    r = rates([*SOME, row("missed repair"), row("correct stop", exists=False)])
    assert r["false_heal_rate"] == pytest.approx(2 / 6)
    assert r["wrong_share"] == pytest.approx(2 / 4)
    assert r["correct_rate"] == pytest.approx(2 / 4)  # of the four that had an answer
    assert r["stop_rate"] == pytest.approx(2 / 6) and r["unsafe"] == 1


def test_a_higher_cutoff_trades_repairs_for_fewer_false_heals():
    curve = cutoff_curve(SOME)
    assert curve[0][1:] == (0.0, 0.0) and curve[-1] == (0.6, pytest.approx(2 / 3), 0.5)
    assert rate_at(curve, 1 / 3) == 0.0  # keeping only the surest answer
    assert rate_at(curve, 2 / 3) == 0.25  # keeping both right ones lets one wrong one in


def test_interval_resamples_whole_workflows():
    same = [row("false heal", task="a")] * 5 + [row("correct repair", task="b")] * 5
    assert interval(same, "false_heal_rate") == (0.0, 1.0)


def test_a_control_is_found_again_when_the_list_shifts():
    from bench.observe import same_control
    a, b, c = ({"role": "link", "name": n, "href": "", "css": n} for n in "abc")
    assert same_control([c, a, b], 0, a) == 1
    assert same_control([a, b, a], 2, a) == 2  # of two the same, the nearer one
    assert same_control([b, c], 0, a) is None
