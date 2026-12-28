"""What a site allows automated visitors to open, read from its robots.txt.

Python's own reader does not understand the * and $ that most sites use, so this is a small one:
the longest matching rule wins, and a tie goes to allowing, as in the published standard.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlsplit

LEAST_PAUSE = 2.0  # seconds between page loads on one site, even where nothing is asked for


@dataclass
class Rules:
    allow: list[str] = field(default_factory=list)
    disallow: list[str] = field(default_factory=list)
    pause: float = LEAST_PAUSE

    def allows(self, url: str) -> bool:
        u = urlsplit(url)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        best = lambda rules: max((len(r) for r in rules if _matches(r, path)), default=-1)
        return best(self.allow) >= best(self.disallow)


def _matches(rule: str, path: str) -> bool:
    ends = rule.endswith("$")
    pattern = ".*".join(re.escape(p) for p in rule.rstrip("$").split("*"))
    return re.match(pattern + ("$" if ends else ""), path) is not None


def parse(text: str) -> Rules:
    """The rules for everyone (`User-agent: *`). Amber has no name of its own that sites would list."""
    rules, for_us, naming = Rules(), False, False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            for_us = value == "*" or (naming and for_us)  # several names may share one group
            naming = True
        elif key:
            naming = False
            if for_us and key == "allow" and value:
                rules.allow.append(value)
            elif for_us and key == "disallow" and value:
                rules.disallow.append(value)
            elif for_us and key == "crawl-delay":
                try:
                    rules.pause = max(rules.pause, float(value))
                except ValueError:
                    pass
    return rules


def read(site: str) -> Rules:
    """No file means no limits. A site that cannot answer is not visited, because we do not know."""
    request = urllib.request.Request(f"{site}/robots.txt", headers={"User-Agent": "Mozilla/5.0 (compatible; personal page reader)"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            return parse(reply.read(1_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return Rules()
        raise PermissionError(f"{site} did not say what automated visitors may open (error {e.code})") from None
    except OSError as e:
        raise ConnectionError(f"could not reach {site}: {e}") from None
