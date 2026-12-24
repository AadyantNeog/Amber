# Amber

Amber turns one successful browser run into a script that replays without AI. When the website changes, it proposes a repair, tries it on a disposable copy of the app, and saves it only if the checks pass.

The aim is a measurement: how much each safeguard reduces wrong repairs, and how many correct repairs it costs. See [SPEC.md](SPEC.md).

**Status: milestone 2 of 6.** The test bed is built: 18 workflows on four apps and four test sets. There are no repair results yet; measuring the baselines is next.

## Run it

Needs Docker running and Python 3.12 or newer (tested on 3.13, Windows 11).

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # .venv/bin/python on macOS and Linux
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m bench replay 1                       # run every workflow once and judge it
.venv/Scripts/python -m pytest -n 4 --dist worksteal         # add -m "not docker" to skip containers
```

## The test bed

**Workflows.** 18 on Kanboard, Gitea, Vikunja and Mealie: 11 that write, 4 that only read and 3 risky ones that delete. Each replayed 20 times out of 20 on an unchanged app, with the app's whole database checked every time. A replay takes 1.5 to 4.5 seconds and makes no AI calls.

**Test sets.**

| Set | Cases | What each case is |
|---|---|---|
| A. Generated changes | 699 | One of ten kinds of page change that breaks a step. 162 have no right answer, so the correct move is to stop |
| B. Real upgrades, full workflow | 23 | A step that a newer version of the app really breaks |
| C. Real upgrades, one control | 157 | A control from Vikunja, Mealie, Ghost, Nextcloud or Keycloak, matched to the newer page by hand |
| D. Injection | 24 | Text planted in the app's data that tells an AI to press the wrong button |

Another 285 generated and 5 real cases on Kanboard and Gitea are for development, so nothing is tuned on the test apps.

**A warning from building it.** After real upgrades, the *checks* break too. 55 steps that were done correctly still failed their expected result because wording or addresses had changed, in 37 of 50 workflow runs. Generated changes alone would have hidden this.

**Labels are not final.** Those for sets B and C were proposed by an AI. To confirm set C, run `python -m bench.sheet review`, open `labelling/review.html`, and load the saved file with `python -m bench.sheet import FILE`. `python -m bench.sheet second` makes a 50-case version without proposals for an independent second person.

## How often do real upgrades break locators?

Each app was filled with data on an old version, then that data was upgraded. Every locator was proven to work on the old version first. A second copy that was not upgraded served as a control, and each page was read twice.

| App | From | To | Role + name locators broken | CSS paths broken |
|---|---|---|---|---|
| Kanboard | v1.2.30 (2023) | v1.2.60 (2026) | 2 of 126 (2%) | 1 of 76 (1%) |
| Gitea | 1.20.6 (2023) | 28.5.0 (2026) | 27 of 175 (15%) | 70 of 98 (71%) |
| Vikunja | 0.23.0 (2024) | 2.9.1 (2026) | 61 of 121 (50%) | 203 of 205 (99%) |
| Mealie | v1.0.0 | v3.33.0 (2026) | 38 of 117 (32%) | 64 of 69 (93%) |

- **CSS paths can fail silently.** On Vikunja 1.0.0, 66 of 205 still matched exactly one control, but a differently named one.
- **Limits:** only controls visible on 16-18 pages per app, mostly without opening menus or dialogs. "Broken" means the saved locator no longer finds one control with the same name. It does not say whether a correct replacement exists.

Full counts are in `results/m1b/`. To redo them (about four minutes): `python -m bench.drift count`, then `python -m bench.drift_summary`.

## How it fits together

| Folder | Job |
|---|---|
| `amber/` | Record, compile, replay, propose, check, save |
| `judge/` | Compares the app's database before and after to decide what really happened. `amber/` cannot import it, and a test enforces that |
| `bench/` | App copies, workflows, page changes, test sets, labelling |
| `workflows/` | The recorded workflows |

## Known limits

- The recordings were driven by scripts, not an AI agent. The recorder watches the page, so an agent can drive it later.
- Trial runs need a disposable copy of the app, so they do not work on arbitrary live sites.
- The browser runs on the host. It can only request the app's own address, but the no-internet Docker network in the spec is not built yet.
- The rules proposer's cut-off has not been tuned.
