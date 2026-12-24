"""Generated page changes, applied to the live page as it loads.

The true target is kept in a WeakSet inside a closure, never as an attribute on the page, so a
system reading the page cannot see it. The harness asks through a randomly named function.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import dataclass

from playwright.sync_api import ElementHandle

from amber.session import Session

_SCRIPT = """
(() => {
  const {kind, tag, text, to, probe} = SPEC;
  const targets = new WeakSet();
  const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  Object.defineProperty(window, probe, {value: (e) => targets.has(e), enumerable: false});
  const apply = () => {
    for (const el of document.querySelectorAll(tag)) {
      if (targets.has(el) || clean(el.textContent) !== text) continue;
      if (kind === 'remove') { el.remove(); continue; }
      targets.add(el);
      const nodes = [...el.childNodes].filter((n) => n.nodeType === 3 && clean(n.data));
      nodes.forEach((n, i) => { n.data = i ? '' : to; });
    }
  };
  new MutationObserver(apply).observe(document, {childList: true, subtree: true, characterData: true});
  document.addEventListener('DOMContentLoaded', apply);
})();
"""


@dataclass(frozen=True)
class Change:
    id: str
    kind: str  # reword | remove. The other types in the spec arrive in M2.
    tag: str  # how to find the target before the change
    text: str
    to: str = ""

    @property
    def answer_exists(self) -> bool:
        return self.kind != "remove"


class Applied:
    """One use of a change: the script that makes it, and the private question 'is this the target?'"""

    def __init__(self, change: Change):
        self.change = change
        self._probe = "_" + secrets.token_hex(8)
        spec = {"kind": change.kind, "tag": change.tag, "text": change.text, "to": change.to,
                "probe": self._probe}
        self.script = _SCRIPT.replace("SPEC", json.dumps(spec))

    def is_target(self, session: Session, element: ElementHandle) -> bool:
        return session.page.evaluate("([p, e]) => window[p](e)", [self._probe, element])
