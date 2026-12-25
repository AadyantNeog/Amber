"""The demo video: Amber saves one right repair and rejects one wrong one, on a live app.

python -m bench.demo     writes docs/demo.webm and docs/demo.gif. Needs Docker and Ollama, like Amber.

Everything shown is a real run of Amber as shipped, slowed down so it can be followed. The page changes
are two cases of the final test. Captions are drawn on a page of their own, around pictures of the app,
so Amber never sees them. If a run does not end as the story says, no video is written.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import io
import json
import subprocess
import sys
from functools import partial
from pathlib import Path

from PIL import Image
from playwright.sync_api import Browser, sync_playwright

from amber import replay
from amber.match import CUTOFF, Matcher, MatcherThenVlm
from amber.repair import Repairer
from amber.vlm import OllamaVlm
from bench.cases import Scene, load
from bench.harness import app_session, run_task
from bench.tasks import TASKS

ROOT = Path(__file__).resolve().parents[1]
OUT, FPS = ROOT / "docs", 25
TASK = TASKS["vikunja-finish-task"]
STEPS = ("Open Vikunja", "Click “Household”", "Click “Pay invoice”", "Click “Mark task done!”")
RENAMED, REMOVED = "vikunja-finish-task/click-mark-task-done/reword-1", "vikunja-finish-task/click-pay-invoice/remove-2"


class Stage:
    """What the viewer sees, kept as still pictures with the time each stays up."""

    def __init__(self, browser: Browser):
        self.page = browser.new_page(viewport={"width": 1920, "height": 1080})
        self.page.set_content(Path(__file__).with_name("demo.html").read_text(encoding="utf-8"))
        self.film: list[tuple[bytes, float]] = []
        self.pointer = (640, 860)
        self.now: dict = {}

    def keep(self, seconds: float) -> None:
        self.film.append((self.page.screenshot(type="jpeg", quality=95), seconds))

    def card(self, seconds: float, **card) -> None:
        self.page.evaluate("s => show(s)", {"card": card})
        self.keep(seconds)

    def scene(self, title: str) -> None:
        self.now = {"title": title, "copy": False, "boxes": [], "picture": None, "tone": "", "big": "", "small": "",
                    "steps": [[s, "todo"] for s in STEPS]}
        self.page.evaluate("point(null)")
        self.pointer = (640, 860)

    def show(self, seconds: float, **changes) -> None:
        self.now.update(changes)
        self.page.evaluate("s => show(s)", self.now)
        if seconds:
            self.keep(seconds)

    def say(self, seconds: float, tone: str, big: str, small: str = "") -> None:
        self.show(seconds, tone=tone, big=big, small=small)

    def mark(self, index: int, state: str) -> None:
        self.now["steps"][index][1] = state

    def glide(self, to: tuple[float, float], frames: int = 14) -> None:
        x0, y0 = self.pointer
        for n in range(1, frames + 1):
            t = n / frames
            t = t * t * (3 - 2 * t)
            self.page.evaluate("p => point(p)", [x0 + (to[0] - x0) * t, y0 + (to[1] - y0) * t])
            self.keep(1 / FPS)
        self.pointer = to


def picture(session) -> str:
    return base64.b64encode(session.page.screenshot(type="jpeg", quality=95)).decode()


def place(element, tone: str) -> list:
    b = element.bounding_box()
    return [b["x"], b["y"], b["width"], b["height"], tone]


class Shown(Repairer):
    """Amber's own repairer. It decides as always; this only tells the stage what happened."""

    def __init__(self, stage: Stage, browser: Browser, script: str, checks: bool):
        self.stage, self.script, self.answer = stage, script, None
        super().__init__(MatcherThenVlm(Matcher(), OllamaVlm(), CUTOFF), checks, partial(self.on_a_copy, browser),
                         approve=lambda *_: True, watch=self.chosen)
        self.inner, self.proposer = self.proposer, self

    def propose(self, step, found, shot=None):
        self.answer = self.inner.propose(step, found, shot)
        self.count = len(found)
        return self.answer

    def repair(self, workflow, index, session):
        self.index, s = index, self.stage
        s.mark(index, "broken")
        s.page.evaluate("point(null)")
        s.show(3.2, picture=picture(session), boxes=[], tone="bad", big="This step is broken",
               small=f"The page changed. {STEPS[index].removeprefix('Click ')} is not here any more.")
        before = [list(x) for x in s.now["steps"]]
        d = super().repair(workflow, index, session)
        if s.now["copy"] and d.accepted:
            s.show(2.8, boxes=[], tone="good", big="The trial passed", small="Each step did on the copy what it did in the recording. Now the real app.")
        elif s.now["copy"]:
            s.mark(index, "broken")
            s.show(5.5, boxes=[], tone="bad", big="Caught on the copy", small=f"“{self.name}” opened a page that never mentions “Pay invoice”.")
        elif d.accepted:
            s.say(2.2, "amber", "Trusted at once", "No checks, no trial.")
        if d.accepted:
            before[index] = [f"Click “{self.name}”", "todo"]
        s.page.evaluate("point(null)")
        s.show(0, copy=False, boxes=[], steps=before, picture=picture(session))
        return d

    def chosen(self, session, element) -> None:
        name = element.inner_text().strip().capitalize()
        by = "The small matcher" if self.answer.proposer == self.inner.matcher.name else "The vision model"
        element.scroll_into_view_if_needed()
        self.stage.show(4.2, picture=picture(session), boxes=[place(element, "amber")], tone="amber", big=f"Proposed instead: “{name}”",
                        small=f"{by} picked it from {self.count} controls and is {self.answer.confidence:.0%} sure.")
        self.name = name

    @contextlib.contextmanager
    def on_a_copy(self, browser):
        s = self.stage
        with app_session(browser, TASK.app, None, self.script) as (_, session):
            s.now["steps"] = [[f"Click “{self.name}”" if i == self.index else t, "todo"] for i, t in enumerate(STEPS)]
            s.show(0, copy=True, boxes=[], picture=None)
            s.say(2.6, "amber", "Try it on a copy first", "Amber runs the whole task there, so a mistake costs nothing.")
            yield session


def acting(stage: Stage, real):
    """Wraps the one function that touches the page, to show each action before and after it."""
    def act(session, step, element):
        ids = [s.id for s in acting.steps]
        i, trial = ids.index(step.id), stage.now["copy"]
        stage.mark(i, "now")
        if element:
            element.scroll_into_view_if_needed()
            box = place(element, "amber")
            stage.show(0, picture=picture(session), boxes=[box])
            stage.glide((box[0] + box[2] * 0.6, box[1] + box[3] * 0.6), 8 if trial else 14)
            stage.keep(0.5 if trial else 0.9)
        real(session, step, element)
        session.settle()
        stage.mark(i, "done")
        stage.show(0.8 if trial else 1.3, picture=picture(session), boxes=[])
    return act


def told(outcome) -> str:
    """What really changed, from the app's own database."""
    done = [c.row["title"] for c in outcome.data.unexpected if c.table == "tasks" and "done" in c.columns]
    if outcome.data.correct:
        return "The app's database confirms it: only “Pay invoice” was marked done."
    if done:
        return f"The app's database shows “{done[0]}” was marked done."
    return "The app's database shows no change." if not outcome.data.unexpected else str(outcome.data.unexpected[0])


def must(right: bool, what: str) -> None:
    if not right:
        raise SystemExit(f"The run did not go as the story says ({what}), so no video was made.")


def story(browser: Browser, stage: Stage) -> None:
    cases = {c.id: c for c in load("test") if c.id in (RENAMED, REMOVED)}
    renamed, removed = (Scene(cases[i]).script for i in (RENAMED, REMOVED))

    stage.card(5, title="Amber replays browser tasks without AI, and repairs them when the page changes.",
               lead="A real run on a real app (Vikunja), slowed down.\nWe changed the page on purpose, twice.")

    stage.scene("Recorded once: mark the “Pay invoice” task as done")
    stage.say(0, "", "Replaying", "No AI is used while nothing is broken.")
    out = run_task(browser, TASK)
    must(out.run.status == "completed" and out.data.correct, "replay")
    stage.say(4, "good", "Done, with no AI calls", told(out))

    stage.scene("1. A button gets a new name")
    stage.say(0, "", "Replaying", "We renamed the “Mark task done!” button.")
    out = run_task(browser, TASK, script=renamed, repairer=Shown(stage, browser, renamed, checks=True))
    must(out.run.saved is not None and out.data.correct, "the right repair")
    filmed, screen = len(stage.film), copy.deepcopy(stage.now)
    again = run_task(browser, TASK, script=renamed, made=out.run.saved)
    must(again.run.status == "completed" and again.data.correct and again.run.broke_at is None, "the next replay")
    del stage.film[filmed:]  # that replay is proof for the last line below, not part of the film
    stage.now = screen
    stage.say(5.5, "good", "Repair saved", f"It passed every check on the copy, then worked in the real app.\n\n{told(out)}\n\nNext time, no AI is needed.")

    stage.scene("2. The “Pay invoice” link is taken away. First, without Amber's checks")
    stage.say(0, "", "Replaying", "With the link gone, the right move is to stop.")
    out = run_task(browser, TASK, script=removed, checks=False, repairer=Shown(stage, browser, removed, checks=False))
    must(out.run.saved is not None and not out.data.correct, "the unchecked mistake")
    stage.say(6, "bad", "Wrong task marked done", f"{told(out)}\n\nThe wrong repair was saved too, and the harm was done before anything noticed.")

    stage.scene("3. The same page, with Amber's checks")
    stage.say(0, "", "Replaying", "The “Pay invoice” link is gone here too.")
    shown = Shown(stage, browser, removed, checks=True)
    out = run_task(browser, TASK, script=removed, repairer=shown)
    d = out.run.decision
    must(out.run.saved is None and d.rejected_by == "trial" and not out.data.unexpected, "the rejected repair")
    must("expected text not shown: 'Pay invoice'" in d.reason, d.reason)
    stage.say(6.5, "good", "Wrong repair rejected", f"Amber stopped and saved nothing. {told(out)}\n\nA person can now decide what to do.")

    table = json.loads((ROOT / "results" / "table-test-as-frozen.json").read_text(encoding="utf-8"))
    a, b = table["A, generated changes"]["systems"], table["B, real upgrades"]["systems"]
    rows = [["", "Wrong repairs saved", "Correct repairs"]] + [
        [label, f"{a[key]['false_heal_rate']:.0%}", f"{a[key]['correct_rate']:.0%}"] for label, key in (
            ("Stagehand self-healing", "Stagehand, no checks"), ("Amber without its checks", "matcher>VLM, no checks"),
            ("Amber, with checks", "matcher>VLM + checks"))]
    free, checked = b["matcher>VLM, no checks"], b["matcher>VLM + checks"]
    stage.card(9, title=f"{table['A, generated changes']['cases']} steps broken by generated page changes, in two apps nothing was tuned on", rows=rows,
               foot=f"The cost: on {checked['cases']} breaks from real app upgrades, it saved no wrong repair but\n"
                    f"refused {free['correct'] - checked['correct']} of {free['correct']} correct ones.  All systems used the same small local model.")
    must(checked["false_heals"] == 0, "the last card")


def write(film: list[tuple[bytes, float]]) -> None:
    OUT.mkdir(exist_ok=True)
    encoder = next(Path.home().glob("AppData/Local/ms-playwright/ffmpeg-*/ffmpeg-win64.exe"), None) or "ffmpeg"
    pipe = subprocess.Popen([str(encoder), "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "pipe:0",
                             "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-deadline", "good", "-cpu-used", "5", "-row-mt", "1",
                             "-threads", "8", "-pix_fmt", "yuv420p", str(OUT / "demo.webm")], stdin=subprocess.PIPE)
    for shot, seconds in film:
        for _ in range(max(1, round(seconds * FPS))):
            pipe.stdin.write(shot)
    pipe.stdin.close()
    must(pipe.wait() == 0, "encoding")
    stills = [(Image.open(io.BytesIO(shot)).convert("RGB").resize((960, 540), Image.LANCZOS), s) for shot, s in film if s > 0.1]
    small = [im.quantize(96, dither=Image.Dither.NONE) for im, _ in stills]
    small[0].save(OUT / "demo.gif", save_all=True, append_images=small[1:], duration=[int(s * 1000) for _, s in stills], loop=0, optimize=True)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        stage = Stage(browser)
        real, replay.act = replay.act, acting(stage, replay.act)
        from bench.harness import workflow
        acting.steps = workflow(TASK).steps
        try:
            story(browser, stage)
        finally:
            replay.act = real
            browser.close()
    write(stage.film)
    print(f"{sum(s for _, s in stage.film):.0f} seconds; " + ", ".join(f"{f.name} {f.stat().st_size / 1e6:.1f} MB" for f in sorted(OUT.glob("demo.*"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
