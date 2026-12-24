"""Checks made before anything is clicked. Trial and post-checks reuse replay.run."""
from __future__ import annotations

import re

from .dom import url_shape
from .workflow import Step

# Words that raise the stakes. A repair may not introduce one the recorded element lacked.
RISKY_WORDS = re.compile(r"\b(delete|remove|destroy|erase|discard|purge|reset|revoke|publish|send|"
                         r"share|invite|transfer|pay|permissions?)", re.I)


def _risky_words(element: dict) -> set[str]:
    link = re.sub(r"[^A-Za-z]+", " ", url_shape(element.get("href", "")))
    text = " ".join([element.get("name", ""), element.get("text", ""), element.get("title", ""), link])
    return {w.lower() for w in RISKY_WORDS.findall(text)}


def pre_check(step: Step, element: dict, same_locator: int) -> str:
    """Why this element must not be used, or ''."""
    if element["disabled"]:
        return "element is disabled"
    if step.action == "fill" and not element["editable"]:
        return "element cannot be typed into"
    if step.action == "click" and element["editable"] and element["role"] in ("textbox", "searchbox", "combobox"):
        return "element is a field, not something to click"
    if element["href"].startswith(("http:", "https:", "//", "mailto:", "javascript:")):
        return "link may leave the app"
    if added := _risky_words(element) - _risky_words(step.target["fingerprint"]):
        return f"looks riskier than the original: {', '.join(sorted(added))}"
    if same_locator != 1:
        return "no locator finds only this element"
    return ""
