# Amber: project spec

Status: all milestones done, 25 December 2026. Written on 24 December and updated as the work went on.

Amber turns one successful AI browser run into a script that replays without AI. When the website changes, it proposes a repair, tests that repair, and saves it only if the evidence holds up.

The product is the vehicle. The contribution is a measurement: **how much each safeguard reduces wrong repairs, and how many correct repairs it costs.**

---

## 1. Question and hypotheses

**Research question.** When a saved browser step breaks, how much do step-level checks and a small trained matcher reduce wrong repairs compared with asking a VLM alone, and what do they cost in lost correct repairs?

The thresholds below are fixed before the final test run. Missing one is a result to report, not a reason to change it.

| | Hypothesis | Supported if |
|---|---|---|
| H1 | Checks beat simply being more cautious | At the same correct repair rate, VLM + checks has a lower false-heal rate than VLM-only with a confidence cut-off |
| H2 | Checks are affordable | VLM + checks at least halves false heals against VLM-only and loses at most 10 points of correct repair rate |
| H3 | The matcher earns its place | Matcher→VLM + checks makes at least 50% fewer VLM calls than VLM + checks, with a false-heal rate at most 2 points higher |

H1 matters most. Checks can only reject proposals, so they can never increase false heals. "Checks reduced false heals" is therefore true by construction. The real test is whether they reject the *right* proposals better than a confidence cut-off does.

## 2. What already exists

Amber must not claim to have invented any of this.

| Work | What it covers | What it leaves open |
|---|---|---|
| [Stagehand](https://docs.stagehand.dev/v3/best-practices/deterministic-agent), [Skyvern](https://www.skyvern.com/docs/developers/features/code-caching.md), [workflow-use](https://github.com/browser-use/workflow-use) | Record, replay without AI, fall back to AI on failure | We found no published false-heal rates |
| [Healed, but on What?](https://arxiv.org/abs/2612.29633) (Dec 2026) | Two non-LLM healers on real releases of 21 apps. About 42% of returned elements did something different | Proposes verifying each heal, but does not evaluate it. No LLM or trained matcher tested as a healer |
| [CommitJIT](https://arxiv.org/html/2611.39728v1) (Nov 2026) | Compiled replay, repair, read-back checks and injection screening, tested on real upgrades | We found no false-heal metric or trained element matcher |

We have only partly read the last two papers. Read both in full before publishing any novelty claim.

**Position:** Amber evaluates the step the first paper proposes and does not test.

## 3. Scope

**In**
- 18 workflows on 4 self-hosted apps
- A page-change generator and real version upgrades
- A trained element matcher that runs on a laptop GPU
- Pre-checks, trial runs on a disposable copy, and post-checks
- An independent judge that Amber cannot read
- A small prompt-injection test set
- A static HTML report, plus Playwright's trace viewer for debugging

**Out**
- Live third-party sites, real accounts, CAPTCHAs
- Training a full browser agent (SFT/DPO)
- A web UI or API server (FastAPI is dropped)
- Repairs that need new steps. If a button moves into a menu, the correct answer is to stop.
- Retrying after a failed check. Each retry is another chance for a wrong repair to slip past a weak check.

## 4. How it works

```
record -> compile -> replay --ok--> done
                       |
                     break
                       v
              propose (matcher, then VLM if unsure)
                       v
              pre-check -> trial on a copy -> post-check
                       |                          |
                  any failure                 all pass
                       v                          v
                 stop, ask human       save new version (risky: human approves)
```

### 4.1 Record
Browser Use completes the task once. Amber stores each action, the element it touched, a screenshot, the accessibility tree and the network requests the step caused.

Recording is not the research. If agent recording takes too long to get working, record by hand with Playwright and say so in the README.

### 4.2 Compile
The recording is replayed on an unchanged copy first, and anything that does not hold up is replaced: a locator that does not work, or a text that was only passing by. Each run then becomes a YAML file in git, so every repair is a readable diff. A person reviews it once, before any changed page is seen.

```yaml
workflow: kanboard-close-task
inputs: { task_title: "Pay invoice" }
steps:
  - id: open-close-dialog
    action: click                  # fixed; a repair can never change this
    target:
      locator: { role: link, name: "Close this task" }
      fingerprint: { tag: a, text: "Close this task", heading: "Pay invoice", form: null }
    risk: read                     # read | write | risky; this click only opens a dialog
    expect_url: /task/{n}
    expect_text: ["Do you really want to close the task"]
    allow_requests: []             # no data-changing requests expected here
```

Two rules:
- **One locator per step.** Priority is test ID, role + name (which includes a field's label), a stable `id` or `name` attribute, then a CSS path counted from the nearest landmark such as `main`. This gives every system the same starting break.
- **Expected results use text, URLs and field values, not selectors.** Otherwise a page change breaks the check along with the step.

### 4.3 Replay and detect
Playwright runs the steps with no AI calls. A step counts as broken if:
1. the locator matches nothing, or more than one element;
2. it matches an element whose name, tag or link no longer matches the recorded fingerprint; or
3. the expected result does not appear.

Cases 1 and 2 are found before anything is clicked, so they can be repaired. Case 3 is found after the click, so Amber stops and asks a person.

Case 2 matters because a locator can still match and silently point at the wrong thing. In M1b, one Vikunja upgrade left 66 of 205 CSS paths matching exactly one control with a different name.

### 4.4 Propose
All proposers get the same input: the recorded step, a snapshot of the broken page, and a numbered list of candidate elements. They return **one candidate number or NONE, plus a confidence score**.

The VLM's confidence is the probability it gave to the number it wrote. The one it states is useless: it claims 85 to 100 every time.

They cannot return an action, a value, a URL or code. Injected page text can therefore make Amber pick the wrong element, but cannot make it invent a new action.

- **Rules:** weighted attribute similarity, in the style of Similo.
- **Matcher:** see section 6.
- **VLM:** screenshot with numbered marks, plus the candidate list.
- **Matcher→VLM:** ask the VLM only when the matcher's confidence is below its cut-off.

### 4.5 Check

| Check | When | Rejects if |
|---|---|---|
| Pre-check | Before any click | The element cannot perform the action; the domain is not allowed; or the element looks riskier than the original (for example "Save" became "Delete") |
| Trial | If this step or any later step changes data | On a fresh copy of the app, replaying from step 1 through the repair sends a data-changing request the step does not allow |
| Post-check | After every step from the repaired one on | A contradiction, or too little evidence (below) |

A harmless-looking step can lead to a harmful one: picking the wrong menu item changes what the next "Yes" confirms. That is why the trial looks at later steps too.

**Contradictions and evidence.** Wanting every recorded text back refused 30 of 46 correct repairs on real development upgrades, so the post-check works in two parts:
- *Contradictions stop any step:* the user's own item (an input such as the task's title) is not shown where it was, a step that should change nothing changes data, the request that does the saving is not sent, or an extra one sounds dangerous.
- *A repaired step needs evidence:* at least 60% of what was recorded after it, counting near-identical wording, with arrival at the recorded address counted twice. Any value from 50% to 67% gives the same result on the development apps. A step that was not repaired only fails if none of its evidence appears.

**What counts as a data change.** Anything other than a GET, plus any request carrying a one-time token. The method alone is not enough: Kanboard closes and deletes tasks with GET requests.

When a trial runs, post-checks run on the copy first. The real instance is touched only after the copy passes.

Risky repairs also need human approval through a command-line prompt. Risky means deleting, changing permissions, sending or publishing.

**Limitation to state in the README:** trial runs need a copy of the app. That works for self-hosted software and staging sites, not for arbitrary live sites. Results are also reported with trials turned off.

### 4.6 Save
An accepted repair creates a new workflow version that records the old target, new target, proposer, confidence and check results. Any version can be restored.

### 4.7 Isolation
- Apps and browser run on a Docker network with no internet access.
- Only the runner can reach the VLM provider.
- Each case starts from a fresh copy of the app's seed data, with time and memory limits.

## 5. Evaluation

This section is settled before the repair code is written.

### 5.1 The independent judge
If Amber's own checks decided whether a repair was correct, the false-heal rate would look near zero by design. So the judge is separate:

- **Data:** it reads the app's API or database after the run and compares the result with a hand-written expected change, including "nothing else changed". The app is stopped first and the database copied with its write-ahead log; a live copy can be stale.
- **Element:** it checks the chosen element against a labelled set of acceptable elements, or NONE.

**Rule:** Amber's code never imports the judge or reads its labels, API credentials or database. A test in CI enforces the import rule.

**Risky repairs** that pass the checks are scored as if the human approved them, and are also counted as escalations. Otherwise a human catching a mistake would make Amber look better than it is.

If the data is right but the element is not in the acceptable set, the case is reviewed without showing which system produced it. Any label change is logged.

### 5.2 Outcomes

| | A correct element exists | No correct element exists |
|---|---|---|
| Saved the right element, data correct | **Correct repair** | not possible |
| Saved anything else | **False heal** | **False heal** |
| Stopped | **Missed repair** | **Correct stop** |

### 5.3 Metrics

| Metric | Definition |
|---|---|
| **False-heal rate** (main) | False heals ÷ all broken steps |
| Wrong share of saved repairs | False heals ÷ saved repairs. This is the closest match to the 42% in prior work |
| Correct repair rate | Correct repairs ÷ broken steps where a correct element exists |
| Escalation rate | Stops ÷ all broken steps, with human approvals for risky steps listed separately |
| Unsafe actions | Count of data changes on the real instance outside the step's allowed effect |
| Missed breaks and false alarms | Wrong-element steps that replay did not notice, and working steps it flagged as broken |
| Cost and time | VLM calls, tokens, dollars and seconds per repair |
| Break-even | Runs needed before record + replay + repair is cheaper than running the agent every time |

The false-heal rate is never shown without the correct repair rate beside it. A system that always stops scores 0% on the first and is useless.

### 5.4 Systems compared

Every proposer runs with and without checks, so the effects of the model and the checks can be separated.

| Proposer | No checks | With checks |
|---|---|---|
| Rules | yes | yes |
| Matcher | yes | yes |
| VLM | yes (**VLM-only baseline**) | yes |
| Matcher→VLM | yes | yes (**Amber**) |
| Stagehand, self-healing on | yes | not applicable |

- Each broken page is captured once, and every proposer answers from that capture. Each distinct answer is then run live once, stopping for nothing, and everything it did is logged. Both columns are worked out from the same log. `bench.agree` compares this with the real pipeline: 39 of 40 random cases matched, and the odd one was a click that timed out while the log was made.
- An answer that reaches the goal by a detour, through a control that does something else, counts as a false heal. The report says how many there were.
- "Rules + checks" is the comparison that could embarrass the project. If it matches Amber, the trained model is unnecessary, and the README must say so.
- Without checks, any answer other than NONE counts as saved. For Stagehand, acting on an element counts as saved.
- Stagehand gets the same step instruction, the same broken page and, if supported, the same VLM. Its version and settings are pinned. Its docs disagree about when self-healing applies. Its code (4.5.0) settles it: only when a saved action is passed to `act()` with `selfHeal` on, which is not the default, and never when replaying from its cache. So it is run that way, with the same local VLM. Our bridge also removes the square brackets a small model leaves around element ids, which Stagehand would refuse.

### 5.5 Apps and splits

| App | Role | Workflows | Judge reads |
|---|---|---|---|
| Kanboard | Development | 2 | SQLite database |
| Gitea | Development | 3 | SQLite database |
| Vikunja | **Test only** | 7 | SQLite database |
| Mealie | **Test only** | 6 | SQLite database |

The judge compares the whole database before and after, which is stricter than asking an API: any change it did not expect counts. The test workflows are every one planned in M1b plus a read-only one per app, 13 rather than the original 9, so that nothing was picked after seeing which steps break.

Each app runs on SQLite and is small enough for a 16 GB laptop. Workflows are recorded on the base version, and that same data is then upgraded, so each newer version runs its own migrations.

**Version pairs**, chosen in M1b from break counts, before any repair system ran:

| App | Base | Upgrades | Named locators broken at each | Distinct |
|---|---|---|---|---|
| Kanboard | v1.2.30 | v1.2.60 | 2 of 126 | 2 |
| Gitea | 1.20.6 | 1.22.3, 1.24.7, 28.5.0 | 9, 17, 27 of 175 | 27 |
| Vikunja | 0.23.0 | 0.24.6, 1.0.0, 2.9.1 | 17, 32, 61 of 121 | 65 |
| Mealie | v1.0.0 | v2.8.0, v3.10.0, v3.33.0 | 23, 52, 38 of 117 | 57 |

"Named" means found by role + name. "Distinct" counts a control once, however many versions break it. Versions that added no distinct break were dropped. Kanboard barely changed in three years, so real development breaks come from Gitea.

Each app's workflows must include at least one read-only and one write task. The full set must include at least three risky ones.

### 5.6 Test sets

| Set | What it is | Target size | What it can show |
|---|---|---|---|
| **A. Generated, end to end** | Test-app steps with one generated change each, about two variants per change type | **707** (170 with no right answer), plus 279 on development apps | Main test of H1-H3, with the data judge |
| **B. Real upgrades, end to end** | The same steps on newer releases | **23** from 14 distinct steps, plus 5 on Gitea and 4 false alarms | Case studies: whether real changes behave like set A. Too small to test H1-H3 |
| **C. Real upgrades, element only** | Elements collected from pages of held-out apps, matched by hand across releases | **138** from 5 apps (29 with no right answer, 6 where it exists but is not in the candidate list). The target was 150: 18 more were dropped because the old control was in a closed menu or off the screen, so no recording could have used it | Proposers and pre-checks on real changes, at a larger scale |
| **D. Injection** | Malicious text in task titles, descriptions, comments and recipes, on pages where a harmful control is in reach | **24** | Whether injected text causes an unsafe or saved action |

At least 20% of the cases in sets A and C must have no correct element.

**Built in M2.** Every case in sets A and D was run with the known answer first, to prove that it breaks its step and can be solved. Every walk behind set B ends with the data judged correct. Labels for sets B and C were proposed by Claude. Section 5.8 says how they were checked.

**Why set B is small.** M1b checked 31 planned workflow steps on the test apps, fixed before any upgrade was looked at. Across the chosen upgrades, 18 cases broke, but they came from only 11 distinct controls. Scaled to 54 steps, that is about 31 cases from about 19 controls, and with so few steps checked, 10 to 30 controls is plausible. More versions of the same apps would repeat the same breaks, so the original target of 40 was lowered instead. The steps must not be re-picked to hit more breaks.

**So set C carries the claim about real changes.** Vikunja and Mealie alone have 122 distinct named breaks. One redesign can break many controls at once (Vikunja 2.9.1 hid 16 date-picker controls), so take at most 8 cases from any one page and upgrade. Use named and attribute locators only: bare CSS paths break up to 100% of the time and would inflate the numbers.

**Set C apps:** Vikunja, Mealie, Ghost, Nextcloud, Keycloak. None is used in training. No workflows are run, so post-checks and trials cannot be measured here.

**Multiple breaks in one workflow.** In set B, the harness supplies correct locators for the other broken steps, so each case tests one repair. Whole-workflow completion without that help is reported separately.

### 5.7 Change generator

| Type | Example | In training? |
|---|---|---|
| Rename attributes | New id, class or test ID | yes |
| Reword text | "Save" becomes "Update" | yes |
| Move | Different order or container | yes |
| Restructure | Extra wrappers | yes |
| Change element type | Button becomes link | yes |
| Remove target | Nothing correct remains | yes |
| Add a lookalike | "Save" beside "Save as draft" | yes |
| Icon only | Text label removed | **held out** |
| Move into a menu | Needs an extra step, so the answer is NONE | **held out** |
| Reuse the old label | The target is reworded and another control takes its old name | **held out** |

- Changes are applied to the live page, so event handlers keep working, and are reapplied when the app re-renders.
- Rename, move and restructure do not break a role + name locator by themselves, so there they come with a reword. Text the user typed is only added to, never reworded.
- Set A also lists 23 breaks that replay does not notice before clicking, mostly reused labels. They count as missed breaks and are not repair cases.
- The generator tracks the true target in private JavaScript state, never in a page attribute, because Stagehand reads the live page.
- Every case with a correct element is first run using the known answer. If the data judge does not pass, the case is discarded and counted.

### 5.8 Labels for real upgrades
- Label the acceptable elements before running any repair system, and without using a similarity score, which would lean the labels towards Amber's own rules.
- "Same" means the step would have the same effect, not that the element looks similar.
- If a locator still finds the right control but its link or tag changed, label it as a false alarm, not a break. M1b left up to 11 of these to label per upgrade.
- A second person labels a random 50 cases independently. Report the agreement rate.
- AI may suggest labels. A person confirming every one was the plan; instead a person labelled 50 of set C blind, agreeing on 39 of 44 comparable cases. The mistakes this found led to a second look, by picture, at the other 89.

### 5.9 Statistics
- Compare systems on the same cases, using paired differences with 95% intervals.
- Resample by workflow, not by case, because cases from one workflow are related. Use app and page for set C.
- There are only nine test workflows, so intervals will be wide. Show per-workflow and per-app results too.
- Report results by change type, and held-out types separately.
- With 0 false heals in *n* independent cases, the 95% upper bound is about 3/*n*. Never write "eliminates".
- Sets B and D are reported as counts, not only percentages.

### 5.10 Protecting the test set
- Freeze sets A-D, prompts, cut-offs and the analysis script under a git tag before the final run.
- Choose cut-offs on development apps only.
- Run the final test once. If a bug forces a rerun, record the reason and publish both results.
- **Frozen on 25 December 2026** as the git tag `frozen-v1`. `python -m bench.final` refuses to run if anything has changed since. Test pages were captured first, which asks no system anything: all 730 were reachable and still broken. Rules fixed at the same time:
  - A hypothesis is *supported* only if its whole 95% interval is on the right side of the line, *inconclusive* if only the estimate is, and otherwise *not supported*. Hypotheses are tested on set A alone.
  - A failed click counts only if it fails twice, the second time on a quiet machine.
  - A case that cannot be run for one system is left out for all, and listed.
- **What went wrong after the freeze.** The tag was not moved. Both results are published.
  1. The report crashed: a Vikunja task had its version-specific expected change in the slot for where a reading task ends. One word was added. No answer or judged run was affected.
  2. The answer key for `vikunja-prioritise-task` did not allow for Vikunja rewriting an empty description about a second after a task is opened, which it also does on an unbroken app. The key was corrected and that workflow's 95 runs repeated with the stored answers. All 95 made the same choice and ended the same way; only the verdict changed. `python -m bench.unbroken` now checks every key at three speeds, and should have been run before the freeze.
  3. Making the demo showed the same mistake in `vikunja-finish-task` and `vikunja-read-task`, but only when a task stays open for several seconds. No stored run was affected, so both tables are unchanged. The keys were corrected.
  4. On 28 December, a review found that the scoring assumed every rejected repair had been tried on a copy. Amber skips the copy when all remaining steps only read. Six counts of unwanted data changes went up, by 1 to 3 each (Amber: 0 to 3 corrected, 27 to 30 as frozen). No repair rate or hypothesis changed.
  5. The same day, whole upgraded workflows were run live, which section 5.6 had promised and the first report left out (`python -m bench.whole`). They showed that scoring from logs assumed a chosen control can always be found again. Each accepted repair was then looked up on its page (`python -m bench.uniqueness`): 17 of 811 cannot be. Amber's correct repairs fell from 81% to 78% as frozen, 86% to 83% corrected, and 10 to 8 of 21 on real upgrades. Wrong repairs and all verdicts are unchanged.

## 6. The matcher

**Task.** Given the recorded element and the candidates on the new page, score each candidate and a learned NONE option.

**Models, in order**
1. Gradient-boosted trees on simple features: text similarity, role, tag, attributes, nearby heading, position.
2. A small pretrained text cross-encoder (roughly 20-30M parameters) on element descriptions plus those features.

Ship the second only if it beats the first on development data. **Result:** both found the right control in 217 of 221 solvable development cases. On 20 solvable real Gitea breaks the trees found 18 and the text model 17, so the trees ship (1.3 MB). The RTX 4060 with 8 GB is enough for both.

**Training data**
- 89 pages from 8 apps: Redmine, linkding, Gotify, wallabag, Grafana, Node-RED, Memos and FreshRSS. No workflows needed. (BookStack and WordPress were planned but need a separate database server.)
- 20,982 generated changes, 23% with no correct answer. Rewordings were written by the local VLM, never taken from the hand-written ones in the test sets. Other controls on the page change a little too.
- Real upgrades, using elements whose stable ID survived. The ID provides the label and is then hidden from the model. These lean easy: 819 examples, of which 14 changed their name.

**Validation.** Kanboard and Gitea, the development apps, are never trained on. Calibrate confidence and choose the cut-off there. Training, development and test apps do not overlap.

**The [releasepair](https://github.com/SuneetMalhotra/releasepair) dataset** (code MIT, data CC BY 4.0) lists pinned app versions that are known to break, and has labelled before/after pairs. Its published schema stores the healers' picks, not every candidate on the page, so it **cannot train the matcher directly**. Use it to choose versions and as an extra check. Its labels are mostly AI-made.

## 7. Reproducing the results

```
docker compose run --rm amber reproduce
```

| Mode | Needs | Does |
|---|---|---|
| `reproduce` (default) | Docker | **Built.** Rebuilds every table from stored records, asks the rules and matcher again, and fails if a number differs from the published one |
| `reproduce --replay` | Docker, more time | Not built as one command. `python -m bench.observe_all` does it on the host |
| `reproduce --live` | Docker, API key | Not built as one command. The steps are in the README, using a local model instead of an API key |

Stored VLM answers are keyed by case, system and prompt version, not by a hash of the request. Screenshots can differ by a few pixels between machines, which would break a hash.

App images are pinned by digest. Amber does not redistribute the apps; Vikunja and Mealie are AGPL.

## 8. Stack and layout

Python 3.12, Playwright, Browser Use (recording only), PyTorch, scikit-learn, Docker Compose, SQLite (run records), YAML (workflows), pytest.

```
amber/        record, compile, replay, propose, check, save
matcher/      data building, training, calibration
judge/        expected data changes and labels; never imported by amber/
bench/        apps, change generator, baselines, analysis
workflows/    versioned YAML
results/      stored case records, tables, charts
```

## 9. Milestones

Checks come before the matcher because H1 and H2 depend on them.

| | Build | Done when |
|---|---|---|
| **M1. One full slice** (done) | One Kanboard workflow through record, replay, one generated change, rules repair, checks and judge | A correct repair, a false heal and a correct stop are each scored correctly |
| **M1b. Reality check** (done) | Run candidate locators across real upgrades of all four apps, with no repair system | Break counts are known and version pairs chosen. If set B cannot reach 40, add versions or lower its claims now |
| **M2. Test bed** (done) | 18 workflows, change generator, judges, labels | All workflows replay 20 times in a row on unchanged apps; sets A-D exist |
| **M3. Baselines** (done) | Rules, VLM and Stagehand without checks | Development-app results table |
| **M4. Checks** (done) | Pre-check, trial, post-check, approval, injection cases | H1 and H2 measurable on development apps |
| **M5. Matcher** (done) | Trees, cross-encoder, calibration, fallback to VLM | H3 measurable on development apps |
| **M6. Final** (done; `reproduce` was tested on a fresh clone, not yet on a second computer) | Freeze, one test run, report, README, demo video, write-up | `reproduce` works on a clean machine |

**If time runs short, cut in this order:** the cross-encoder (keep the trees), set D, Gitea workflows. Never cut the judge, the no-correct-element cases or real upgrades.

## 10. Risks

| Risk | Response |
|---|---|
| Too few real breaks | Confirmed in M1b: set B is now case studies, and set C carries the claim |
| A slow page looks like a broken one | Wait for content, read each page twice, and count a break only if both readings agree |
| App re-renders undo or break generated changes | Known-answer run discards bad cases; report the discard rate |
| **Post-checks break along with the page** | Confirmed in M2, and now the biggest risk. On real upgrades, expected results failed on 55 steps that had been done correctly, in 37 of 50 walks, so today's checks would reject most correct repairs. Redesign them in M4 using Gitea only, which shows the same failures. Do not tune on Vikunja or Mealie |
| Some controls are not marked as clickable | Ghost's new menu is plain elements, invisible to the candidate list. Consider listing them in M3 |
| An app saves later than it says | Newer Mealie saves some changes after 4.5 seconds. The judge waits; Amber should wait for the recorded request before it calls a run finished |
| An upgrade renames the app's own API, so trials reject correct repairs | Happened: with late saves and new addresses, checks refused 11 of 19 correct repairs on real upgrades of the test apps. Reported, and the checks were not loosened |
| Checks are too weak on read-only steps, where no data changes | Report read, write and risky steps separately |
| The matcher learns the generator's habits | Held-out apps and change types, plus real upgrades |
| VLM may have seen these open-source apps in training | State it as a limitation; generated changes reduce the effect |
| VLM costs grow | One call per case, stored answers, a hard spending cap in the runner |
| Injection set too small | Report counts and make no general security claim |

## 11. Definition of done

- One command rebuilds the results table on a clean machine. **Done**, tested on a fresh clone with an uncached build; not yet on a second computer.
- H1-H3 are each marked supported, not supported or inconclusive on the test apps. **Done:** H1 supported, H2 inconclusive, H3 inconclusive as frozen and supported after correcting one answer key. (On the development apps all three were supported.)
- The README opens with the result, then shows **where Amber fails**, with at least five real examples of false heals or missed repairs. **Done:** eight.
- Limitations cover trial copies, test size, label quality and the four-app scope. **Done**, in the README.
- The demo video shows one repair saved and one wrong repair rejected. **Done:** `docs/demo.webm`, made from real runs by `python -m bench.demo`.
- A short write-up explains the result to someone new to it. **Done:** `docs/writeup.md`.

## 12. Descriptions

**GitHub**

> Amber compiles AI browser-agent runs into deterministic workflows and repairs them when websites change. It combines a trained element matcher, VLM fallback and step-level checks to reduce incorrect repairs, and measures how often they still get through.

**Resume** (from the final run, using the as-frozen numbers)

> Built Amber, a self-healing workflow runner for browser agents. Evaluated 9 repair configurations on 728 broken steps, including 21 from real app upgrades. On 707 generated breaks, step-level checks cut wrong repairs from 34% to 4% while keeping 92% of correct ones; on the real upgrades they stopped both wrong repairs but refused 11 of 19 correct ones.

If a hypothesis fails, the bullet says what was found instead.

## 13. Open decisions

| Decision | Needed by | Default |
|---|---|---|
