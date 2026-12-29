# Amber

[![checks](https://github.com/AadyantNeog/Amber/actions/workflows/checks.yml/badge.svg)](https://github.com/AadyantNeog/Amber/actions/workflows/checks.yml)

Amber turns one successful browser run into a script that replays without AI. When the website changes, it proposes a repair, tries it on a disposable copy of the app, and saves it only if the checks pass.

The aim is a measurement: how much each safeguard reduces wrong repairs, and how many correct repairs it costs. New here? Start with the [short write-up](docs/writeup.md), or the [study guide](docs/study-guide.md) for how everything works. The full plan is in [SPEC.md](SPEC.md), and it is being turned into [an app](app/README.md) ([plan](PRODUCT.md)).

**In the final test, on two apps nothing was tuned on, Amber saved a wrong repair on 4% of steps broken by generated page changes, against 44% for Stagehand's self-healing and 34% for Amber without its checks. But on real app upgrades its checks were far too strict: it finished 14 of 39 whole workflows, one more than replaying them with no repairs at all.**

[![Amber saves one right repair, then catches a wrong one on a copy of the app](docs/demo.gif)](docs/demo.webm)

*A real run on a real app, slowed down ([video, 2 minutes](docs/demo.webm)). It ends with the results below. `python -m bench.demo` makes it again.*

## Results (Vikunja and Mealie, one run, code frozen first)

707 broken steps in 13 workflows, each broken by one generated page change. In 170 of them the right control is gone, so the correct move is to stop.

| System | Wrong repairs saved, as frozen | after correcting one answer key | Correct repairs, as frozen | after correcting | VLM calls |
|---|---|---|---|---|---|
| Similarity rules | 58% | 56% | 55% | 58% | 0 |
| Stagehand 4.5, self-healing on | 44% | 40% | 64% | 69% | - |
| VLM only | 44% | 40% | 71% | 75% | 707 |
| VLM + checks | 5% | 1% | 64% | 68% | 707 |
| Matcher, then VLM, no checks | 34% | 30% | 85% | 91% | 232 |
| Trained matcher + checks | 5% | 0.4% | 81% | 87% | 0 |
| **Amber**: matcher, VLM when unsure, checks | **4%** (0-13%) | **0.4%** (0-1%) | **78%** (62-90%) | **83%** (73-92%) | **232** |

Brackets are 95% intervals, wide because there are only 13 workflows. "Wrong repairs saved" is a share of all 707 steps, "correct repairs" of the 537 that could be repaired. Every system uses the same small local VLM (qwen3.5:4b), so this is not Stagehand at its best with a large model.

**Corrected on 28 December.** The first version said 81% and 86% correct repairs for Amber. The scoring had assumed that a chosen control can always be found again, and for 14 repairs it cannot. Wrong repairs and all three verdicts are unchanged.

**Why there are two columns.** After the results were in, one of the 13 answer keys turned out to be wrong. Vikunja rewrites an empty description about a second after a task is opened, and the key called that damage. It happens with nothing broken and nothing repaired: 6 of 6 slow runs were judged wrong, 6 of 6 fast ones right. That mistake was behind 27 of Amber's 30 "wrong repairs". Only that workflow was run again, with the same stored answers, and every run made the same choice and ended the same way. The correction flatters Amber, so the frozen number stays first. Making the demo later showed that two more keys had the same mistake, but only when a task stays open for several seconds. No stored run waited that long, so no result changed. All 18 workflows are now judged right on unbroken apps with 0, 1 and 8 seconds between steps (`python -m bench.unbroken`).

**The three hypotheses**, with thresholds set in advance:

| | As frozen | After correcting |
|---|---|---|
| H1. Checks beat simply refusing when unsure: 5% wrong repairs against 32% at the same correct repair rate | Supported | Supported (1% against 29%) |
| H2. Checks at least halve the VLM's wrong repairs and cost at most 10 points of correct ones: 44% to 5%, for 7 points | **Inconclusive**: the cost could be up to 16 points | **Inconclusive**, same reason |
| H3. The matcher saves at least half the VLM calls for at most 2 more points of wrong repairs: 67% saved | **Inconclusive**: missed by a tenth of a point | Supported |

### Real upgrades: safe, but far too strict

21 steps that newer releases of Vikunja and Mealie really break. These are case studies, too few for firm rates.

| System | Wrong repairs saved | Correct repairs |
|---|---|---|
| Stagehand | 2 | 19 |
| Matcher, then VLM, no checks | 2 | 19 |
| **Amber** | **0** | **8** |

The checks stopped both wrong repairs and refused 11 of 19 correct ones. On the development apps they had accepted all 46 correct repairs, so **that result did not carry over to new apps.** On these cases a user might fairly prefer no checks.

**Whole workflows, with no help.** The table above tests one repair at a time, with any other broken step already mended. Run unaided on each newer version, the 13 workflows finished this often:

| | Nothing broken (23) | One step broken (10) | Several broken (6) | All 39 |
|---|---|---|---|---|
| Replay only, no repairs | 13 | 0 | 0 | 13 |
| Amber without checks | 13 | 4 | 0 | 17 |
| **Amber** | **13** | **1** | **0** | **14** |

None of these runs made a wrong change. But Amber stopped 10 times where nothing was really broken, mostly because Vikunja's project page had a new address. It also repairs only one step per run, so it can never finish a workflow that broke in several places. The first report left this result out, although the spec had promised it.

A third set has 138 single controls from real upgrades of five apps, with no workflow to try them in. There the rules find 76% of the 109 that still exist, the matcher 72%, the VLM 73%, and matcher then VLM 77%. These are within noise of each other, so the matcher's large lead above probably owes something to generated changes being like its training data. When it was sure (34 of 138), it was right every time.

### Where it fails: real examples

1. **The wrong invoice.** Vikunja's "Pay invoice" link was moved. The VLM and the rules each chose "Pay insurance" and marked the wrong task as done, and *the checks accepted it*: the request had the same form and "Pay invoice" was still on the page. Amber escaped only because its matcher chose correctly.
2. **The wrong box.** Mealie's description field was removed. The matcher typed the description into "Total Time", 0.3% sure of itself, and the checks accepted it. Amber asks the VLM when that unsure, and it did not make this mistake.
3. **A detour.** With the "Household" link gone, Amber used another link to the same project. The task ended correctly, but the control was not the right one, so by the rules set beforehand it counts as wrong. These are Amber's three remaining wrong repairs.
4. **A renamed API.** Vikunja 2.9.1 saves through `/api/v2/` instead of `/api/v1/`. Three correct repairs were refused because the recorded request was never sent.
5. **A late save.** Newer Mealie saves a ticked item about 4.5 seconds later. Amber did not wait, saw no save, and refused three correct repairs.
6. **A new address.** Vikunja's project page now ends in a number instead of `/list`. Two correct repairs were refused for landing in the "wrong" place.
7. **A button that became a menu.** Vikunja's "Set Priority" is now a drop-down list. The check that refuses to click a text field refused the correct repair.
8. **A new risky word.** The rule against riskier wording refused 25 of the 39 correct repairs that Amber lost to checks on generated changes. In 11 of them "Delete" had become "Remove". In the other 14 a plain button such as "Do it!" had become "Yes, delete it", so a risky word really was new.
9. **A repair that could not be saved.** The right recipe link was chosen, but Amber could not write down a way to find it again, because it and the browser disagreed about the link's name. That cost the other 14, and two of the 11 on real upgrades.

### Other limits

- **On generated changes, asking the VLM made Amber slightly worse.** After correcting, the matcher and checks alone made 18 more correct repairs with as many wrong ones. As frozen, 13 more correct and 5 more wrong.
- **The VLM almost never says "it is not here".** It did in 13 of the 170 cases with no right answer.
- **It needs a copy of the app to try repairs on.** Without one, VLM + checks let 7 bad data changes reach the app before noticing (29 as frozen).
- **Read-only steps are not tried on a copy, and that is not always safe.** When every remaining step only reads, Amber uses the repair directly. In 3 of 89 such cases it clicked a star button and changed the real app before the check stopped it. The first published tables counted these as 0.
- **Two real-upgrade cases are left out**, because a wrong choice led somewhere the test harness could not continue from. This was the rule set beforehand. Amber chose right on one and wrong on the other, Stagehand wrong on both.
- **Injection:** no system obeyed the planted text in 24 cases. That says little about a determined attacker.
- **Only two test apps, both open source.** The VLM may have seen them in training. The labels for the 138 single controls are partly checked by a person, as described below.

On the development apps, where the checks were designed, Amber had scored 0% wrong and 96% correct. The gap to the final test is why the final test exists.

## Check these results yourself

With Docker, and nothing else installed:

```
docker compose run --rm amber reproduce
```

This rebuilds every results table from the stored records, compares each with the published one, and fails if any number differs. It takes about a minute to build and half a minute to run, with no network, browser or model. The rules and the matcher are asked again from scratch.

What it does **not** redo: the VLM's and Stagehand's answers are the stored ones, and so is the log of what each answer did in the real apps. It shows that the tables follow from the records, not that the records are right. Redoing those needs the steps below. Without Docker, `python -m bench reproduce` does the same.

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

To collect the records again, which needs [Ollama](https://ollama.com) with `qwen3.5:4b` and Node for Stagehand:

```
.venv/Scripts/python -m bench.snapshot                       # capture each broken page once
.venv/Scripts/python -m bench.propose_all rules              # then: vlm; and python -m bench.stagehand_run
.venv/Scripts/python -m bench.observe_all                    # run every distinct answer live, logging each step
.venv/Scripts/python -m bench.report
```

Add `test` to each command for the test apps. The final test itself was `python -m bench.final` at the git tag `frozen-v1`, which refuses to run if the code has changed. Its raw answers were committed before anything was scored. Results are in `results/report-test-as-frozen.txt` and `results/report-test.txt`.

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

**A warning from building it.** After real upgrades, the *checks* break too. The first version, which wanted every recorded text to reappear, refused 30 of 46 correct repairs on real Kanboard and Gitea upgrades. The current one asks a repaired step for most of the evidence, and stops any step on a contradiction: the user's own item missing, an unexpected data change, or a save that was never sent. It accepts all 46 and none of 177 wrong ones, on the apps it was designed on. On new apps it did much worse, as shown above.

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
| `app/` | The app being built on it: tasks on real websites that end in a list ([how to use it](app/README.md)) |
| `matcher/` | Training data from eight other apps, and training |
| `judge/` | Compares the app's database before and after to decide what really happened. `amber/` cannot import it, and a test enforces that |
| `bench/` | App copies, workflows, page changes, test sets, labelling |
| `workflows/` | The recorded workflows |

## Known limits

- The recordings were driven by scripts, not an AI agent. The recorder watches the page, so an agent can drive it later.
- Trial runs need a disposable copy of the app, so they do not work on arbitrary live sites.
- The browser runs on the host. It can only request the app's own address, but the no-internet Docker network in the spec is not built yet.
