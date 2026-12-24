"""Workflows on disk: one YAML file per workflow, with every earlier version kept."""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

FINGERPRINT = ("tag", "role", "name", "text", "type", "id", "name_attr", "cls", "test_id", "href",
               "title", "placeholder", "heading", "neighbours", "css", "box")


@dataclass
class Step:
    id: str
    action: str  # goto | click | fill | select. A repair never changes this.
    value: str | None = None  # path for goto, text for fill, option label for select
    target: dict | None = None  # {"locator": ..., "fingerprint": ...}
    risk: str = "read"  # read | write | risky
    expect_url: str | None = None
    expect_text: list[str] = field(default_factory=list)
    allow_requests: list[str] = field(default_factory=list)  # data changes this step may make
    must_send: list[str] = field(default_factory=list)  # the one that does the saving; at least one is required


@dataclass
class Workflow:
    workflow: str
    app: str
    inputs: dict[str, str]
    steps: list[Step]
    version: int = 1
    # Data-changing requests the app makes by itself at any moment, such as renewing a login.
    background: list[str] = field(default_factory=list)
    reviewed_by: str | None = None
    history: list[dict] = field(default_factory=list)

    def with_inputs(self, **values: str) -> Workflow:
        """A runnable copy with ${name} placeholders filled in."""
        unknown = values.keys() - self.inputs.keys()
        if unknown:
            raise ValueError(f"unknown inputs: {sorted(unknown)}")
        merged = {**self.inputs, **values}
        out = copy.deepcopy(self)
        out.inputs = merged
        out.steps = [Step(**_swap(asdict(s), {f"${{{k}}}": v for k, v in merged.items()}))
                     for s in self.steps]
        return out

    def repaired(self, index: int, target: dict, record: dict, values: dict[str, str]) -> Workflow:
        """The next version, with one step's target replaced and nothing else changed.

        `values` are the inputs of the run that found the target; they become placeholders again.
        """
        out = copy.deepcopy(self)
        to_names = {v: f"${{{k}}}" for k, v in {**self.inputs, **values}.items()}
        old = out.steps[index].target
        out.steps[index].target = _swap(target, to_names)
        out.version += 1
        out.history.append({"version": out.version, "step": out.steps[index].id,
                            "old_locator": old["locator"],
                            "new_locator": out.steps[index].target["locator"], **record})
        return out

    def save(self, folder: Path) -> Path:
        path = folder / f"{self.workflow}.yaml"
        if path.exists():
            previous = load(path)
            if previous.version >= self.version:
                raise ValueError(f"{path.name} is already at version {previous.version}")
            archive = folder / "history" / f"{self.workflow}.v{previous.version}.yaml"
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_bytes(path.read_bytes())
        write(self, path)
        return path


def _swap(value, pairs: dict[str, str]):
    if isinstance(value, str):
        for old, new in pairs.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_swap(v, pairs) for v in value]
    if isinstance(value, dict):
        return {k: _swap(v, pairs) for k, v in value.items()}
    return value


def parameterise(steps: list[Step], inputs: dict[str, str]) -> list[Step]:
    pairs = {v: f"${{{k}}}" for k, v in inputs.items()}
    return [Step(**_swap(asdict(s), pairs)) for s in steps]


def fingerprint(element: dict) -> dict:
    return {k: element[k] for k in FINGERPRINT if element.get(k)}


def write(wf: Workflow, path: Path) -> None:
    data = asdict(wf)
    data["steps"] = [{k: v for k, v in s.items() if v not in (None, [], {})} for s in data["steps"]]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110),
                    encoding="utf-8", newline="\n")


def load(path: Path) -> Workflow:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["steps"] = [Step(**s) for s in data["steps"]]
    return Workflow(**data)
