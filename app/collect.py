"""Collecting a list from a page, taught by pointing at one item."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import ElementHandle, Page

_JS = Path(__file__).with_name("collect.js").read_text(encoding="utf-8")
_JS = _JS[_JS.index("() =>"):]


@dataclass
class Collect:
    item: dict  # what an item looks like: tag, path of tags, class names
    links: str = ""  # the shape of the items' links, with * where they differ
    usual: int = 0  # how many there were when it was taught
    keep: list[str] = field(default_factory=list)  # show only items with one of these words; empty shows all
    pages: int = 1  # how many pages of results to read


def describe(element: ElementHandle) -> dict:
    return element.evaluate(f"(e) => ({_JS})().describe(e)")


def read(page: Page, item: dict) -> tuple[list[dict], dict | None]:
    """Every item, without repeats. If they no longer look as taught, also what they look like now."""
    got = page.evaluate(f"(item) => ({_JS})().read(item)", item)
    items = got["items"]
    starts = {re.match(r"(\w+:)? ?", i["title"])[1] for i in items}
    if len(items) > 2 and len(starts) == 1 and (label := starts.pop()):  # "Title: ..." on every one says nothing
        items = [{**i, "title": i["title"][len(label):].strip()} for i in items]
    unique = {(i["link"], i["title"]): i for i in reversed(items)}
    return list(reversed(unique.values())), None if got["exact"] else got["now"]


def link_shape(items: list[dict]) -> str:
    """'/abs/*' for a list of paper links: the parts that every link shares."""
    paths = [urlsplit(i["link"]).path.strip("/").split("/") for i in items if i["link"]]
    if not paths:
        return ""
    length = max({len(p) for p in paths}, key=[len(p) for p in paths].count)
    same = [p for p in paths if len(p) == length]
    return "/" + "/".join(part[0] if len(set(part)) == 1 and len(same) > 1 else "*" for part in zip(*same))


def doubt(wanted: Collect, items: list[dict], changed: bool) -> str:
    """Why these items may not be the right ones, or ''."""
    if not items:
        return f"found nothing to collect, where there were {wanted.usual} when taught"
    if wanted.links:
        shape = re.compile(re.escape(wanted.links).replace(r"\*", "[^/]+") + "/?$")
        fit = sum(bool(shape.match(urlsplit(i["link"]).path)) for i in items)
        if fit < 0.5 * len(items):
            return f"the items link to different kinds of pages than before ({fit} of {len(items)} fit {wanted.links})"
    if changed:
        return "the list looks different from when it was taught"
    return ""


def kept(wanted: Collect, items: list[dict]) -> list[dict]:
    words = [re.compile(rf"\b{re.escape(w)}s?\b", re.I) for w in wanted.keep]
    return [i for i in items if not words or any(w.search(f"{i['title']} {i['detail']}") for w in words)]
