# Amber

Amber turns one successful browser run into a script that replays without AI. When the website changes, it proposes a repair, tries it on a disposable copy of the app, and saves it only if the checks pass.

The aim is a measurement: how much each safeguard reduces wrong repairs, and how many correct repairs it costs. See [SPEC.md](SPEC.md).

**Status: milestones 1 and 1b.** One Kanboard workflow runs through the whole pipeline, and we have counted how often real upgrades break saved locators. There are no repair benchmark results yet: the milestone 1 cases show that the pipeline and the judge work, not how well Amber repairs.

## Run it

Needs Docker running and Python 3.12 or newer (tested on 3.13, Windows 11).

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # .venv/bin/python on macOS and Linux
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m bench m1
.venv/Scripts/python -m pytest -n 4 --dist worksteal         # add -m "not docker" to skip containers
```

`bench m1` closes a task in Kanboard, then changes the page and repairs it with and without checks. Browser traces go to `results/m1/traces/`; open one with `playwright show-trace <file>`.

## Milestone 1 cases

| Page change | System | Outcome |
|---|---|---|
| "Close this task" reworded | rules, no checks | correct repair |
| "Close this task" reworded | rules + checks | correct repair |
| "Close this task" removed | rules, no checks | **false heal**: saved "Edit the task" instead |
| "Close this task" removed | rules + checks | correct stop: the trial run caught it |

## How often do real upgrades break locators?

Each app was filled with data on an old version, then that data was upgraded. Every locator was proven to work on the old version first. A second copy that was not upgraded served as a control, and each page was read twice.

| App | From | To | Role + name locators broken | CSS paths broken |
|---|---|---|---|---|
| Kanboard | v1.2.30 (2023) | v1.2.60 (2026) | 2 of 126 (2%) | 1 of 75 (1%) |
| Gitea | 1.20.6 (2023) | 28.5.0 (2026) | 27 of 175 (15%) | 85 of 99 (86%) |
| Vikunja | 0.23.0 (2024) | 2.9.1 (2026) | 61 of 121 (50%) | 197 of 199 (99%) |
| Mealie | v1.0.0 | v3.33.0 (2026) | 38 of 117 (32%) | 99 of 99 (100%) |

- **CSS paths can fail silently.** On Vikunja 1.0.0, 46 of 199 still matched exactly one control, but a differently named one.
- **Limits:** only controls visible on 16-18 pages per app, mostly without opening menus or dialogs. "Broken" means the saved locator no longer finds one control with the same name. It does not say whether a correct replacement exists.

Full counts are in `results/m1b/`. To redo them (about four minutes): `python -m bench.drift count`, then `python -m bench.drift_summary`.

## How it fits together

| Folder | Job |
|---|---|
| `amber/` | Record, compile, replay, propose, check, save |
| `judge/` | Reads the app's database to decide what really happened. `amber/` cannot import it, and a test enforces that |
| `bench/` | App copies, page changes, running cases |
| `workflows/` | Saved workflows, with earlier versions in `workflows/history/` |

## Known limits

- The recording was driven by a Playwright script, not an AI agent. The recorder watches the page, so an agent can drive it later.
- Trial runs need a disposable copy of the app, so they do not work on arbitrary live sites.
- The browser runs on the host. It can only request the app's own address, but the no-internet Docker network in the spec is not built yet.
- Only two page changes exist, and the rules proposer's cut-off has not been tuned.
