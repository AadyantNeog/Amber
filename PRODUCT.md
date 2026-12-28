# Amber, the app: plan

28 December 2026. The research project ([SPEC.md](SPEC.md)) is finished. This is the plan for a small app built on it.

**Show Amber a web task once. It repeats the task on your computer without AI, and asks you instead of guessing when the page changes.**

The first user is the author, and the first two jobs are finding internships and following new papers.

## The first version

1. **Teach.** Do the task once in a browser that Amber opens. Name what may change, such as the search words.
2. **Run.** Now or on a schedule. Save the list, text or file it collected, and mark what is new since last time.
3. **Review.** See each run with screenshots. If the page changed, approve or reject the proposed repair.

It only reads and downloads. It never signs in for you, applies, sends, buys or deletes. A local web page is enough: no desktop packaging, visual editor, chat, skill library or learning system.

## Does it work on real websites?

Amber had only ever run on apps hosted for its own tests, so this was tried before building any screens. Each task was recorded once and replayed five times in fresh browsers, on 28 December. Anything that would change data was blocked. A separate check, written for each site, decided whether the right thing had been collected.

| Site | Task | Amber as it is | With three fixes |
|---|---|---|---|
| arXiv | Today's machine learning papers | Stopped before the page had loaded | 5 of 5 |
| Hugging Face | Trending papers | Did not open in time | 5 of 5 |
| Greenhouse (Anthropic) | Search jobs | 2 of 5 stopped, 3 of 5 returned unfiltered results as a success | 5 of 5 |
| Lever (Palantir) | Filter by internship | 0 of 5 | 4 of 5, one stopped with an error |
| Ashby (OpenAI) | Filter by employment type | Finished before the page had redrawn | 5 of 5 |
| Y Combinator | Science jobs | 0 of 5 | 5 of 5 |

The three fixes, first tried in a throwaway script and now part of [the app](app/README.md):
1. A blocked request is not a data change. Visitor tracking was stopping three of the sites.
2. A run ends only when the recorded address is reached and the page is still.
3. A page counts as open once it can be used, not when its last picture has loaded.

This is one afternoon on six sites. It says nothing yet about how long a recording lasts.

**Sites are used only where their rules for automated visitors allow it.** arXiv allows its daily lists but not its search, and asks for 15 seconds between pages. Internshala does not allow its internship search or detail pages, and LinkedIn is left out. Amber does not disguise itself or get around blocks.

## What had to be fixed in the engine

All of these are in `app/`. The research engine in `amber/` is unchanged, because the published results depend on it.

| Problem | Where it was seen | Plan |
|---|---|---|
| Finishing too early and calling it a success | Greenhouse, arXiv, Ashby | The fixes above, and compare the whole address, including the search words |
| Saving an error page as a success | Hugging Face's weekly page did not exist yet | Treat "not found" and empty results as a failure |
| Stopping when nothing is wrong | Upgraded test apps, see the README | If a check is unsure on a read-only step, show the page and ask. Remember the answer |
| Changing data by mistake on read-only tasks | A star button in the final test | Block every request that could change data before it leaves. A repair can then be tried on the real site, with no copy |
| Only one repair per run | Upgraded test apps | Repair several steps, and save them together |
| No way to collect anything | Never built | Collect a list, and save a PDF when asked |
| Dates and counts inside names | "Contract (1)", "week/2026-W53" | Recognise them when recording and let the user name them |

The vision model is dropped. On generated changes it made results slightly worse.

## Order of work

| Step | Done when |
|---|---|
| 1. Try real sites | **Done**, above |
| 2. Fix the engine and collect results | **Done.** Six tasks run from the command line and collect a list. Results and limits are in [app/README.md](app/README.md) |
| 3. Build the web page | **Done.** Teaching, running, approving, topic filters, several companies per task, daily runs, more pages of results and saving PDFs all work from the page. Tested by scripts; the author has not used it for real yet |
| 4. Use it every day for a month | Published: how often it worked, broke, asked for help and got something wrong |

Changes to the checks must be measured on apps not used so far. The answers for Vikunja and Mealie have been seen.

**When to stop.** If fewer than half the recordings survive the month, the app is not useful for arbitrary websites. The fallback is a tool for development teams, who have test copies of their own apps.
