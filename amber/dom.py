"""Reading elements from a page, and the text clean-up shared by recording and repair."""
from __future__ import annotations

import json
import re
from importlib.resources import files
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import ElementHandle, Locator, Page

HELPERS = files("amber").joinpath("dom.js").read_text(encoding="utf-8")
# Drop leading comments so the file can be used as an expression.
HELPERS = HELPERS[HELPERS.index("() =>"):]

_TOKEN = re.compile(r"^[0-9a-f]{32,}$", re.I)
_TOKEN_PARAM = re.compile(r"csrf|xsrf|authenticity_token|nonce", re.I)


def _segment(s: str) -> str:
    return "{token}" if _TOKEN.match(s) else "{n}" if s.isdigit() else s


def url_shape(url: str) -> str:
    """A URL without its host, with ids and one-time tokens replaced, so runs can be compared."""
    if url.startswith(("javascript:", "mailto:", "#")):
        return url.split(":")[0] + ":" if ":" in url else url
    u = urlsplit(url)
    path = "/".join(_segment(p) for p in u.path.split("/"))
    query = "&".join(f"{k}={'{token}' if _TOKEN_PARAM.search(k) else _segment(v)}"
                     for k, v in sorted(parse_qsl(u.query, keep_blank_values=True)))
    return path + (f"?{query}" if query else "")


def changes_data(method: str, url: str) -> bool:
    """Whether a request looks like it changes data.

    The method alone is not enough: Kanboard closes and deletes tasks with GET requests. Such
    links carry a one-time token to prove intent, so a token also counts.
    """
    return method not in ("GET", "HEAD", "OPTIONS") or "{token}" in url_shape(url)


def candidates(page: Page) -> tuple[list[dict], list[ElementHandle]]:
    """Every visible control on the page, as descriptions and matching live handles."""
    array = page.evaluate_handle(f"() => ({HELPERS})().elements()")
    described = array.evaluate(f"(els) => {{ const h = ({HELPERS})(); return els.map(h.describe); }}")
    props = array.get_properties()
    handles = [props[str(i)].as_element() for i in range(len(described))]
    return described, handles


def describe(target: Locator | ElementHandle) -> dict:
    return target.evaluate(f"(e) => ({HELPERS})().describe(e)")


def text_lines(page: Page) -> list[str]:
    return page.evaluate(f"() => ({HELPERS})().lines()")


def best_locator(element: dict, others: list[dict]) -> dict:
    """The one locator saved for an element: test id, role + name, id or name attribute, CSS path."""
    if element["test_id"] and sum(o["test_id"] == element["test_id"] for o in others) == 1:
        return {"test_id": element["test_id"]}
    if element["role"] and element["name"]:
        same = [o for o in others if (o["role"], o["name"]) == (element["role"], element["name"])]
        if len(same) == 1:
            return {"role": element["role"], "name": element["name"]}
    # Ids with digits are often generated afresh on every load, so they are not trusted.
    if element["id"] and not re.search(r"\d", element["id"]) and sum(o["id"] == element["id"] for o in others) == 1:
        return {"css": f"[id={json.dumps(element['id'])}]"}
    if element["name_attr"]:
        same = [o for o in others if (o["tag"], o["name_attr"]) == (element["tag"], element["name_attr"])]
        if len(same) == 1:
            return {"css": f"{element['tag']}[name={json.dumps(element['name_attr'])}]"}
    return {"css": element["css"]}


def locate(page: Page, locator: dict) -> Locator:
    if "test_id" in locator:
        found = page.get_by_test_id(locator["test_id"])
    elif "role" in locator:
        found = page.get_by_role(locator["role"], name=locator["name"], exact=True)
    else:
        found = page.locator(locator["css"])
    return found.filter(visible=True)
