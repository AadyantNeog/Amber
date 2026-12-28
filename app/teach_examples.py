"""Teach the six example tasks again, by script, on the real sites.

python -m app.teach_examples [name ...]     writes app/examples/<name>.yaml

Each site's rules for automated visitors are checked first, and its pause between pages is kept.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

from playwright.sync_api import Page, sync_playwright

from .browser import visit
from .rules import read as read_rules
from .task import EXAMPLES, write
from .teach import Teacher, make, prove, split

INTERN = ["intern", "internship"]


def link(name: str):
    return lambda p: p.get_by_role("link", name=name, exact=True).first.click()


def pick_interns(page: Page) -> None:
    menu = page.get_by_role("combobox", name="Employment", exact=True)
    menu.select_option(label=next(o for o in menu.locator("option").all_inner_texts() if o.startswith("Intern")))


# name: title, address, steps, an example of what to collect, what may change, words to keep
TASKS = {
    "arxiv-machine-learning": ("New machine learning papers on arXiv", "https://arxiv.org/list/cs.LG/recent",
                               [link("new")], "div.list-title", {}, []),
    "trending-papers": ("Trending papers on Hugging Face", "https://huggingface.co/papers",
                        [link("Trending Papers")], "article h3 a, h3 a", {}, []),
    "greenhouse-internships": ("Internships at Scale AI (Greenhouse board)", "https://job-boards.greenhouse.io/scaleai",
                               [lambda p: p.get_by_role("textbox", name="Search").press_sequentially("intern", delay=60)],
                               "td a p", {"company": "scaleai", "search": "intern"}, INTERN),
    "lever-internships": ("Internships at Palantir (Lever board)", "https://jobs.lever.co/palantir",
                          [lambda p: p.get_by_role("button", name="Filter by Work type: All").click(), link("Internship")],
                          "a.posting-title h5", {"company": "palantir"}, []),
    "ashby-internships": ("Internships at Ramp (Ashby board)", "https://jobs.ashbyhq.com/ramp",
                          [pick_interns], "h3.ashby-job-posting-brief-title", {"company": "ramp"}, []),
    "yc-internships": ("Internships at Y Combinator startups", "https://www.ycombinator.com/internships",
                       [], "a.text-linkColor[href*='/jobs/']", {}, INTERN),
}


def teach(name: str) -> str:
    title, address, steps, example, inputs, keep = TASKS[name]
    site, path = split(address)
    try:
        rules = read_rules(site)
        if not rules.allows(address):
            return f"{name}: the site asks automated visitors not to open that page"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                with visit(browser, site, rules) as v:
                    teacher = Teacher(v, path)
                    for step in steps:
                        v.wait_turn()
                        step(v.page)
                        v.page.wait_for_timeout(1500)
                        v.settle()
                    recording = teacher.finish()
                    one = v.page.query_selector(example)
                    if one is None:
                        return f"{name}: the example to collect is not on the page"
                    task, items = make(teacher, recording, one, name, title, inputs, keep)
                prove(browser, task, items, rules)
            finally:
                browser.close()
    except Exception as e:  # one site being down should not stop the others
        return f"{name}: NOT SAVED. {type(e).__name__}: {str(e)[:300]}"
    EXAMPLES.mkdir(exist_ok=True)
    write(task, EXAMPLES / f"{name}.yaml")
    first = "; ".join(f"{i['title'][:60]} [{i['link']}] ({i['detail'][:60]})" for i in items[:2])
    return f"{name}: saved, {len(items)} items linking to {task.collect.links}. {first}"


def main(*names: str) -> int:
    with ThreadPoolExecutor(3) as pool:
        said = list(pool.map(teach, names or TASKS))
    print("\n".join(said))
    return any("NOT SAVED" in s or "not on the page" in s for s in said)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main(*sys.argv[1:]))
