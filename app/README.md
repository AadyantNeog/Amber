# The app

Show Amber a web task that ends in a list. It repeats the task without AI, tells you what is new, and asks when it is not sure. It only reads: every request that could change something is stopped before it leaves your computer.

This is the engine, used from the command line. The web page comes next ([plan](../PRODUCT.md)).

## Use it

After the setup in the [main README](../README.md#run-it) (Docker and Ollama are not needed):

```
.venv/Scripts/python -m app run                                   # run every task and list what is new
.venv/Scripts/python -m app also ashby-internships company=notion # watch another company on the same job board
.venv/Scripts/python -m app teach my-task https://example.com     # show it a task of your own
.venv/Scripts/python -m app show NAME                             # the last run, with its pictures
.venv/Scripts/python -m app approve NAME                          # accept what it asked about
.venv/Scripts/python -m app undo NAME                             # go back to the version before
```

New items are listed in `my/new.md`, and full lists are in `my/results`. Everything about you stays in `my/`, which git ignores.

Six examples come with it: new machine learning papers on arXiv, trending papers on Hugging Face, and internships at Scale AI, Palantir, Ramp and Y Combinator startups.

## What a run can say

| | |
|---|---|
| ok | Everything went as taught |
| ok, after a repair | Something had changed. Amber was at least 90% sure of the repair, the page supported it, and it was saved |
| PLEASE CHECK | It finished, but the address, the list or a repair is in doubt. Nothing is saved until you approve |
| FAILED | It could not finish, and shows no list |

## How well it works

**On the real sites as they are** (28 December 2026): 15 of 15 runs collected the full list after one timing fix. An earlier run looked too soon at a slow page, found nothing, and asked instead of reporting an empty list. arXiv's 365 papers matched the total on its page.

**With one generated change to the page** (`python -m bench.live_changes`): 58 changes on five sites that nothing was built or trained on. The change is made in our own browser, not on the site.

| | Control still there (42) | Control gone (16) |
|---|---|---|
| Right list, reported as fine | 32 | - |
| Right list, asked first | 4 | - |
| Wrong list, asked first | 3 | 3 |
| Stopped | 3 | 13 |
| **Wrong list, reported as fine** | **0** | **0** |

One fix since then should turn some of the four needless questions into repairs. It has not been measured again on these sites.

**What this does not show.** These are generated changes, and the research project found that real redesigns are harder. Six sites on one day say nothing about how long a task lasts. That is what a month of daily use is for.

## Limits

- It collects lists. It cannot download files yet.
- It reads one page of results and does not turn to the next.
- No sign-in, and no sites that need one.
- A task has to stay on one site and in one window.
- Sites that fetch their lists with a request that looks like a change will show nothing.
- It opens only what the site's `robots.txt` allows, and waits at least two seconds between pages, or longer if asked. A site's terms can still say more, so read them before adding one.
