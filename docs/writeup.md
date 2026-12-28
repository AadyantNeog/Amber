# Amber: how often do self-healing browser scripts heal wrong?

Aadyant, 25 December 2026

A browser script that repairs itself can also repair itself wrongly, and report success. I built Amber to measure how often that happens. On 707 deliberately broken steps, checking each repair before saving it cut wrong repairs from 34% to 4%.

## A wrong repair can look like success

Take a script that opens a to-do app and marks "Pay invoice" as done. One day that link is gone. A vision model looks for the closest match and picks "Pay insurance". The script carries on and marks the wrong task as done.

It's easy to count how many broken scripts a tool rescues. I wanted the other number: how often it saves a repair that is wrong.

## Amber tries each repair on a copy first

1. **Record once.** Amber turns one successful browser run into a script.
2. **Replay without AI.** Every later run uses the script alone, until a step breaks.
3. **Propose a repair.** A small trained model (1.3 MB) looks for the missing button or link. If it isn't sure, it asks a vision model that runs on my laptop.
4. **Try it on a throwaway copy of the app.** Amber runs the task there and checks that each step did what it did in the recording. Only then does it touch the real app and save the repair.

To score a run, I compare the app's whole database before and after with the change that should have happened, written out in advance. Amber's own code can't see that answer.

## Checks cut wrong repairs from 34% to 4%

I froze the code, then ran one final test on two open-source apps I had never tuned anything on, Vikunja and Mealie. Each of the 707 steps was broken by one generated page change. In 170 of them the right control was gone, so the correct move was to stop.

| System | Wrong repairs saved | Correct repairs |
|---|---|---|
| Stagehand 4.5, self-healing on | 44% | 64% |
| Vision model alone | 44% | 71% |
| Amber without its checks | 34% | 85% |
| **Amber** | **4%** | **78%** |

Wrong repairs are a share of all 707 steps, and correct repairs a share of the 537 that could be repaired. Every system used the same small local model (qwen3.5:4b), so this isn't Stagehand at its best with a large one. With only 13 workflows, Amber's true rate of wrong repairs could be anywhere from 0% to 13%.

## On real upgrades, the checks were too strict

Generated changes are not real ones, so I also used 21 steps that newer versions of the two apps really break. Amber saved no wrong repairs there, but **refused 11 of the 19 correct ones**. Without checks, it made all 19 but also saved 2 wrong ones. Two more steps couldn't be scored and are left out.

I also ran each whole task on the newer versions with no help. Amber finished 14 of 39, and replaying with no repairs at all finished 13. It stopped 10 times where nothing it needed was broken, and it can only repair one step per run.

That is too few cases for firm rates, but it's a real cost. On the apps I had designed the checks on, they had accepted all 46 correct repairs on real upgrades.

## Where it fails

- **An app changes its own API.** A newer Vikunja saves through a different address, so Amber never saw the request it expected. It refused three correct repairs.
- **An app saves late.** Newer Mealie saves a ticked item about 4.5 seconds later. Amber didn't wait that long and refused three more.
- **A button gets a riskier name.** Amber treats a new risky word as a warning sign. That cost 25 of the 39 correct repairs its checks refused on the generated changes. In 11, "Delete" had become "Remove". In 14, a plain button such as "Do it!" had become "Yes, delete it".
- **A wrong pick can still pass the checks.** When "Pay invoice" was moved, the vision model alone chose "Pay insurance", and the checks let it through. Amber avoided it only because its small model picked correctly.
- **The second opinion didn't help.** On the generated changes, the small model with checks made slightly more correct repairs without the vision model.

## I got some of my own scoring wrong

The 4% is probably too harsh. After the test, I found that 27 of Amber's 30 "wrong repairs" were correct. Vikunja rewrites an empty description about a second after a task is opened, and my answer key counted that as damage.

It happens even when nothing is broken and nothing is repaired. With that one key fixed, Amber saves a wrong repair on 0.4% of steps and Stagehand on 40%.

I still lead with 4%, because I found the mistake after seeing the results and fixing it helps my own number. Both versions are published. I should have tested every answer key on unbroken apps, at several speeds, before the final run.

A later review found a second mistake, this time in my favour. My scoring assumed Amber could always save the repair it chose, and for 14 it couldn't. That took correct repairs from 81% to 78%. I had also left out the whole-task result above. Both are fixed here.

## What I'd do next, and how to check this

I'd make the checks less strict without letting wrong repairs back in: wait for late saves, and accept a new address when the app ends up in the right state. That needs testing on apps I haven't used yet, because I've now seen the answers for these two.

Amber also needs a copy of the app to try repairs on, so it doesn't work on just any website.

- [Watch the two-minute demo](demo.webm), made from real runs.
- [Read the code and full results](../README.md).
- With Docker, `docker compose run --rm amber reproduce` rebuilds every results table from the stored records.
