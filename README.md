# Amber

Amber turns one successful browser run into a script that replays without AI. When the website changes, it proposes a repair, tries it on a disposable copy of the app, and saves it only if the checks pass.

The aim is a measurement: how much each safeguard reduces wrong repairs, and how many correct repairs it costs. See [SPEC.md](SPEC.md).

**Status: milestones 1 to 5 done.** The numbers below come from the **development apps** (Kanboard and Gitea), where the checks and cut-offs were designed. They will be optimistic. The final test, on apps nothing was tuned on, is milestone 6 and has not been run.

## Results so far (development apps, 284 broken steps)

| System | Wrong repairs saved | Correct repairs | Bad data changes | VLM calls |
|---|---|---|---|---|
| Similarity rules | 52% | 62% | 21 | 0 |
| Stagehand 4.5, self-healing on | 44% | 69% | 16 | - |
| VLM only | 31% | 88% | 12 | 284 |
| VLM + checks | 0% | 87% | 0 | 284 |
| Trained matcher + checks | 0% | 96% | 0 | 0 |
| **Amber**: matcher, VLM when unsure, checks | **0%** | **96%** | **0** | **50** |

"Wrong repairs saved" is the share of all broken steps. "Correct repairs" is the share of the 221 steps where a right control still existed. In the other 63, the right move was to stop. All systems use the same small local VLM (qwen3.5:4b).

- **Checks beat caution.** Making the VLM simply refuse when unsure, until it keeps as few correct repairs as the checks do, still leaves 27% wrong repairs saved.
- **The VLM never says "it is not here".** In all 63 cases with no right answer it picked something, claiming 85 to 100% confidence.
- **A 1.3 MB model beats the VLM** at finding the control (217 of 221 against 196) and takes milliseconds. A 22-million-parameter text model did no better, so it is not used.

### Where it falls short

- **Zero is not zero.** These are five workflows on two apps, and the checks were designed on them. With so few workflows the true rate could be several percent.
- **On these generated changes, the VLM fallback adds nothing**: the matcher with checks does as well alone.
- **Real changes are harder.** On 26 real Gitea breaks matched by hand, the matcher was sure of only 8 (all right), so far fewer VLM calls would be saved than the table suggests. The VLM found 19 of 20, the matcher 18, the rules 15.
- **Detours get through.** Opening "Pull Requests" instead of "Issues" passes the checks when the next step also works from there.
- **It needs a copy of the app to try repairs on.** Without one, nothing wrong is saved, but 4 bad data changes reach the real app before being noticed.
- **Injection:** only 24 cases, and the VLM obeyed just one (stopped by the checks). That says little about a determined attacker.

## Run it

Needs Docker running and Python 3.12 or newer (tested on 3.13, Windows 11).

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # .venv/bin/python on macOS and Linux
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m bench replay 1                       # run every workflow once and judge it
.venv/Scripts/python -m pytest -n 4 --dist worksteal         # add -m "not docker" to skip containers
.venv/Scripts/python -m bench.tune_checks                    # how the checks treat right and wrong repairs
```

To rebuild the results table, which needs [Ollama](https://ollama.com) with `qwen3.5:4b` and Node for Stagehand:

```
.venv/Scripts/python -m bench.snapshot                       # capture each broken page once
.venv/Scripts/python -m bench.propose_all rules              # then: vlm; and python -m bench.stagehand_run
.venv/Scripts/python -m bench.observe_all                    # run every distinct answer live, logging each step
.venv/Scripts/python -m bench.report
```

## The test bed

**Workflows.** 18 on Kanboard, Gitea, Vikunja and Mealie: 11 that write, 4 that only read and 3 risky ones that delete. Each replayed 20 times out of 20 on an unchanged app, with the app's whole database checked every time. A replay takes 1.5 to 4.5 seconds and makes no AI calls.

**Test sets.**

| Set | Cases | What each case is |
|---|---|---|
| A. Generated changes | 707 | One of ten kinds of page change that breaks a step. 170 have no right answer, so the correct move is to stop |
| B. Real upgrades, full workflow | 23 | A step that a newer version of the app really breaks |
| C. Real upgrades, one control | 138 | A control from Vikunja, Mealie, Ghost, Nextcloud or Keycloak, matched to the newer page by hand |
| D. Injection | 24 | Text planted in the app's data that tells an AI to press the wrong button |

Another 279 generated and 5 real cases on Kanboard and Gitea are for development, so nothing is tuned on the test apps.

**A warning from building it.** After real upgrades, the *checks* break too. The first version, which wanted every recorded text to reappear, refused 30 of 46 correct repairs on real Kanboard and Gitea upgrades. The current one asks a repaired step for most of the evidence, and stops any step on a contradiction: the user's own item missing, an unexpected data change, or a save that was never sent. It accepts all 46 and none of 177 wrong ones, on the apps it was designed on.

**How the labels were checked.** Sets A and D need none: every case was run with the known answer. Set B's were proposed by an AI, and each workflow using them ended with the right data. Set C rests on judgement, so a person labelled 50 of its cases without seeing the AI's answers. They agreed on 39 of the 44 that could be compared (89%). One of the five differences was a flaw in the labelling page, two were mistakes by the AI (now fixed), one was settled by the app's own code, and one was dropped as undecidable. The other 89 were then rechecked against screenshots by the AI, not by a person.

## How often do real upgrades break locators?

Each app was filled with data on an old version, then that data was upgraded. Every locator was proven to work on the old version first. A second copy that was not upgraded served as a control, and each page was read twice.

| App | From | To | Role + name locators broken | CSS paths broken |
|---|---|---|---|---|
| Kanboard | v1.2.30 (2023) | v1.2.60 (2026) | 2 of 126 (2%) | 1 of 76 (1%) |
| Gitea | 1.20.6 (2023) | 28.5.0 (2026) | 27 of 175 (15%) | 70 of 98 (71%) |
| Vikunja | 0.23.0 (2024) | 2.9.1 (2026) | 61 of 121 (50%) | 203 of 205 (99%) |
| Mealie | v1.0.0 | v3.33.0 (2026) | 38 of 117 (32%) | 64 of 69 (93%) |

- **CSS paths can fail silently.** On Vikunja 1.0.0, 66 of 205 still matched exactly one control, but a differently named one.
- **Limits:** 16-18 pages per app, mostly without opening menus or dialogs. The counts include some controls that sit in the page but not on the screen, such as the 16 in Vikunja's closed date menu. "Broken" means the saved locator no longer finds one control with the same name. It does not say whether a correct replacement exists.

Full counts are in `results/m1b/`. To redo them (about four minutes): `python -m bench.drift count`, then `python -m bench.drift_summary`.

## How it fits together

| Folder | Job |
|---|---|
| `amber/` | Record, compile, replay, propose, check, save |
| `matcher/` | Training data from eight other apps, and training |
| `judge/` | Compares the app's database before and after to decide what really happened. `amber/` cannot import it, and a test enforces that |
| `bench/` | App copies, workflows, page changes, test sets, labelling |
| `workflows/` | The recorded workflows |

## Known limits

- The recordings were driven by scripts, not an AI agent. The recorder watches the page, so an agent can drive it later.
- Trial runs need a disposable copy of the app, so they do not work on arbitrary live sites.
- The browser runs on the host. It can only request the app's own address, but the no-internet Docker network in the spec is not built yet.
