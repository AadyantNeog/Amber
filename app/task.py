"""A taught task on disk: Amber's workflow, plus where it runs and what it collects."""
from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from amber.workflow import Step, Workflow, _swap

from .collect import Collect

ROOT = Path(__file__).resolve().parents[1]
# Everything about the user stays here, and git ignores it. Tests use another folder.
MINE = Path(os.environ.get("AMBER_HOME") or ROOT / "my")
EXAMPLES = Path(__file__).with_name("examples")


@dataclass
class Patch:
    """One change to a task that a run suggests. Saved by itself if nothing is in doubt, or on approval."""
    says: str
    step: str = ""  # empty for a change to what is collected
    field: str = ""  # target | expect_url | expect_text | item | links
    value: object = None


@dataclass
class Task:
    name: str
    title: str
    site: str
    workflow: Workflow
    collect: Collect

    def patched(self, patches: list[Patch], values: dict[str, str], by: str) -> Task:
        """The next version, with every change made together."""
        out = copy.deepcopy(self)
        names = {v: f"${{{k}}}" for k, v in {**self.workflow.inputs, **values}.items() if v}
        flow = out.workflow
        for p in patches:
            value = _swap(copy.deepcopy(p.value), names)
            if p.step:
                setattr(next(s for s in flow.steps if s.id == p.step), p.field, value)
            else:
                setattr(out.collect, p.field, value if p.field == "links" else p.value)
        flow.version += 1
        flow.history.append({"version": flow.version, "by": by, "changes": [p.says for p in patches]})
        return out


def folder(home: Path | None = None) -> Path:
    return (home or MINE) / "tasks"


def save(task: Task, home: Path | None = None) -> Path:
    """Write the task, keeping the version before it so that a change can be undone."""
    path = folder(home) / f"{task.name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        old = path.read_bytes()
        kept = path.parent / "before" / f"{task.name}.v{yaml.safe_load(old)['workflow']['version']}.yaml"
        kept.parent.mkdir(exist_ok=True)
        kept.write_bytes(old)
    write(task, path)
    return path


def write(task: Task, path: Path) -> None:
    data = asdict(task)
    data["workflow"]["steps"] = [{k: v for k, v in s.items() if v not in (None, [], {})} for s in data["workflow"]["steps"]]
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")


def read(path: Path) -> Task:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    flow = data["workflow"]
    flow["steps"] = [Step(**s) for s in flow["steps"]]
    return Task(data["name"], data["title"], data["site"], Workflow(**flow), Collect(**data["collect"]))


def named(title: str, inputs: dict[str, str]) -> str:
    """A title that follows its values: "Internships at Ramp" is kept as "Internships at ${company}"."""
    for k, v in inputs.items():
        if v and f"${{{k}}}" not in title:
            title = re.sub(rf"(?<!\w){re.escape(v)}(?!\w)", lambda _: f"${{{k}}}", title, flags=re.I)
    return title


def called(title: str, inputs: dict[str, str], own: dict[str, str]) -> str:
    """The title to show. Values that it does not mention, but that this run changes, are added."""
    extra = [v for k, v in own.items() if f"${{{k}}}" not in title]
    for k, v in inputs.items():
        title = title.replace(f"${{{k}}}", v[:1].upper() + v[1:])
    return title + (f": {', '.join(extra)}" if extra else "")


def _hidden(home: Path | None) -> Path:
    return folder(home) / "removed.json"


def everything(home: Path | None = None) -> dict[str, Task]:
    """The examples, and the user's own tasks over them. An example the user removed stays away."""
    gone = json.loads(_hidden(home).read_text(encoding="utf-8")) if _hidden(home).exists() else []
    found = {}
    for place in (EXAMPLES, folder(home)):
        for path in sorted(place.glob("*.yaml")):
            if path.stem not in gone:
                found[path.stem] = read(path)
    return found


def remove(name: str, home: Path | None = None) -> None:
    """Stop using a task. Its file is moved aside, not deleted."""
    path = folder(home) / f"{name}.yaml"
    if path.exists():
        aside = path.parent / "before" / f"{name}.removed.yaml"
        aside.parent.mkdir(exist_ok=True)
        path.replace(aside)
    if (EXAMPLES / f"{name}.yaml").exists():
        gone = json.loads(_hidden(home).read_text(encoding="utf-8")) if _hidden(home).exists() else []
        folder(home).mkdir(parents=True, exist_ok=True)
        _hidden(home).write_text(json.dumps(sorted({*gone, name})), encoding="utf-8")
    _write_also({k: v for k, v in also(home).items() if k != name}, home)


def variant(name: str, values: dict[str, str]) -> str:
    """What a run is called: the task, and any values that differ from its own."""
    return name + "".join(f" {k}={v}" for k, v in sorted(values.items()))


def also(home: Path | None = None) -> dict[str, list[dict[str, str]]]:
    """Other values to run a task with every time, such as more companies on the same job board."""
    path = folder(home) / "also.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def add_also(name: str, values: dict[str, str], home: Path | None = None) -> None:
    known = everything(home)[name].workflow.inputs
    if unknown := values.keys() - known.keys():
        raise ValueError(f"{name} has no {', '.join(unknown)}. It has: {', '.join(known) or 'nothing that can change'}")
    more = also(home)
    if values not in more.setdefault(name, []):
        more[name].append(values)
    _write_also(more, home)


def drop_also(name: str, values: dict[str, str], home: Path | None = None) -> None:
    more = also(home)
    more[name] = [v for v in more.get(name, []) if v != values]
    _write_also(more, home)


def _write_also(more: dict, home: Path | None) -> None:
    folder(home).mkdir(parents=True, exist_ok=True)
    (folder(home) / "also.json").write_text(json.dumps(more, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def options(name: str, home: Path | None = None, title: str | None = None, keep: list[str] | None = None, pages: int | None = None) -> Task:
    """Change what a person chooses about a task. The steps stay as they were."""
    task = everything(home)[name]
    if title and title.strip():
        task.title = named(title.strip()[:120], task.workflow.inputs)
    if keep is not None:
        task.collect.keep = [w.strip() for w in keep if w.strip()]
    if pages is not None:
        task.collect.pages = max(1, min(int(pages), 10))
    write_to = folder(home) / f"{name}.yaml"
    write_to.parent.mkdir(parents=True, exist_ok=True)
    write(task, write_to)
    return task


def undo(name: str, home: Path | None = None) -> int:
    """Go back one version. Returns the version now in use."""
    path = folder(home) / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"{name} has not been changed")
    version = read(path).workflow.version
    if version == 1:
        raise FileNotFoundError(f"{name} has no earlier version")
    before = path.parent / "before" / f"{name}.v{version - 1}.yaml"
    if before.exists():
        path.write_bytes(before.read_bytes())
        before.unlink()
    elif (EXAMPLES / f"{name}.yaml").exists():
        path.unlink()
    else:
        raise FileNotFoundError(f"{name} has no earlier version")
    return version - 1
