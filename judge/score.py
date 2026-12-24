"""Name the outcome of one broken step (spec section 5.2)."""
from __future__ import annotations

from .data import DataVerdict

CORRECT_REPAIR = "correct repair"
FALSE_HEAL = "false heal"
MISSED_REPAIR = "missed repair"
CORRECT_STOP = "correct stop"
NEEDS_REVIEW = "needs review"  # the goal was reached through a control that is not a right answer


def outcome(*, saved: bool, answer_exists: bool, chose_target: bool, data: DataVerdict) -> str:
    if not saved:
        return MISSED_REPAIR if answer_exists else CORRECT_STOP
    if chose_target and data.correct:
        return CORRECT_REPAIR
    if data.correct:
        return NEEDS_REVIEW  # right effect through an unlabelled element: a person decides, blind
    return FALSE_HEAL
