# The app

Show Amber a web task that ends in a list, such as internships at a company or new papers in your field. It repeats the task without AI, shows you what is new, and asks when it is not sure.

It only reads. Every request that could change something is stopped before it leaves your computer, so it cannot apply, send, buy or delete anything.

![Amber's page, with new internships and papers](../docs/app.png)

## Start it

Once, in the Amber folder (Docker and Ollama are not needed):

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m playwright install chromium
```

Then double-click `Amber.cmd`, or run `.venv/Scripts/python -m app open`. The page opens in your browser. Leave the black window open while you use it.

## Use it

- **Run all now** runs every task. The first run lists everything, and later runs mark only what is new. Six examples come with it: machine learning papers on arXiv, trending papers on Hugging Face, and internships at Scale AI, Palantir, Ramp and Y Combinator startups.
- **Teach a task** opens a window. Do the task once, press Done, and click the title of one result. Amber finds the others, asks what may change later, and repeats the task to be sure.
- **What to show**, on a task's page, keeps only items with your words, such as "robotics".
- **Run it for something else too** repeats a task for another company on the same job board.
- **Run every day** works while Amber is open. A run missed while it was closed is made when you open it.
- **Save PDF** appears where a list links to one.
- **Needs a look** means that Amber finished but is not sure. It shows what it saw and what it would remember. Nothing is trusted until you say yes.
- **This list is wrong** takes a list back, along with any repair it saved. Please use it: the count at the bottom left is how the app is measured.

Everything about you stays in the `my` folder, which git ignores. The same things can be done from the command line: `python -m app help`.

## How well it works

**On the real sites as they are** (28 December 2026): 15 of 15 runs collected the full list after one timing fix. An earlier run looked too soon at a slow page, found nothing, and asked instead of reporting an empty list. arXiv's 365 papers matched the total on its page.

**With one generated change to the page** (`python -m bench.live_changes`): 58 changes on five sites that nothing was built or trained on. The change is made in our own browser, not on the site.

| | Control still there (42) | Control gone (16) |
|---|---|---|
| Right list, reported as fine | 35 | - |
| Right list, asked first | 1 | - |
| Wrong list, asked first | 3 | 3 |
| Stopped | 3 | 13 |
| **Wrong list, reported as fine** | **0** | **0** |

This is the second run. In the first, 32 were fine and 4 asked first. It led to one fix, for needless questions, so the second is a check of that fix and not a fresh test. The zero was the same both times.

**What this does not show.** These are generated changes, and the research project found that real redesigns are harder. Six sites on one day say nothing about how long a task lasts. Only daily use will.

## Limits

- Pages that show a list, on one site, in one window, with no sign-in.
- Sites that fetch their lists with a request that looks like a change will show nothing.
- It opens only what the site's `robots.txt` allows, and waits at least two seconds between pages, or longer if asked. A site's terms can still say more, so read them before adding one.
- Tested on Windows, by its author and by scripts. Nobody else has used it yet.
