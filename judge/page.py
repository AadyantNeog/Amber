"""Did the workflow end where it should? Needed for tasks that only read, where no data changes.

`ends` is written by hand for each task: part of the final address and text that must be on screen.
"""
from __future__ import annotations

import re


def ends_right(ends: tuple[str, tuple[str, ...]], address: str, lines: list[str]) -> bool:
    pattern, texts = ends
    page = "\n".join(lines)
    return re.search(pattern, address) is not None and all(t in page for t in texts)
