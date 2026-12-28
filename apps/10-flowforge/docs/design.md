# How FlowForge AI is built

## The problem
Every day, week and month people tidy files, add up tables and write the same notices by hand. There are tools for that, but nobody uses them who is afraid of what will happen when he presses the button.

## Decisions
1. **Work everything out first, move files later.** A flow works on a picture of the folder (`Overlay`). All it produces is a list of deeds (move, make, replace, clear away). The real folder is only read.
2. **Three gates.** Rehearsal (made-up files), look (the real folder, reading only), then a person agrees and it runs. A flow that was not rehearsed cannot look, and a list nobody agreed to cannot run.
3. **Only what was agreed to runs.** Right before the run the same sum is done again. If one deed differs from the list, nothing runs.
4. **Copies and undo.** A copy is put aside before anything is touched, and every deed gets a line in a journal. If one fails, all are taken back. After a power cut that happens at the next start. A run can be undone later. A file that a person has changed since is not overwritten.
5. **Fifteen kinds of steps, and no others.** No commands, no sending, no internet. Whatever the AI writes: what is not one of the fifteen is dropped.
6. **The AI only drafts.** For each step it has to quote the words of the request that ask for it, and the program compares the quote with the text. Numbers of days, dates and totals are worked out by the program. The time of a schedule and the direction of a comparison are read from the text by rules. A rule exists only where a small model went wrong again and again, and there it counts more than the answer of the model. An English draft is also held against its request once more at the end: a file name, a figure, a heading, a second time or an "otherwise" that the flow does not show gets a remark, and so does a file that comes out under another name or in another folder when the flow is worked out on a picture of the real folder.
7. **The same flows without AI**, from templates and by editing on the screen.

## The steps (`do`)
find, move, copy, rename, zip, trash, read (a table), keep (some rows), dedupe, sort, sum, save (a table), check (a number, and take one way or the other), note, mail (a draft)

A flow is a directed graph. `after` names the steps before, `when` is `ok` (go on) or `else` (a check did not hold). A step takes the files and the table of the steps before it and hands them on.

`find` chooses by folder, by name (`*.pdf; !*draft*`: with `!` what is left out), by age and by size. The time of a flow is one line of cron with two additions: `L`, the last day of the month, and `LW`, its last working day. A flow can run at several times of a day and on several days of a month. What one line cannot say (every other Friday, once a quarter) is refused and named, never bent into something near it.

## English, Japanese and Chinese requests
The prompt goes by the language of the request, not of the screen: English requests get English examples. The rules that read a request stand in `mend_en.py` for English and in `mend_cjk.py` for Japanese and Chinese; what is done with the result is the same code (`mend.py`). To check a draft the program looks into the tables on this computer, for example to see in which column "Disputed" stands. The model never gets these contents.

## What came from the earlier FlowForge (Go, github.com/yirenqiao/1219)
| Taken over | Changed |
|---|---|
| Reading cron and working out the next time; what was missed is made up for once | Written anew in Python; last day and last working day of the month added |
| Checking a flow (unknown fields, circles, missing partners, all reported at once) | How to mend it, with a button where the program can do it |
| Layout of the picture (layers by the longest path, sorted by their middle) | From top to bottom, large enough to read |
| `{{…}}` in names, replaced exactly once | Short forms such as `{today}` |
| Cleaning up after a crash | Takes everything back, from the journal |
| **Left out:** shell commands, HTTP, branches for cleaning up after a failure | Because all is worked out first, there is nothing to clean up on the way |

React Flow is not used. A flow has about ten steps at most, and the author's earlier code is enough for that. No build step, nothing more to ship.

## Files
`tokens.py` dates and the like inside names / `cron.py` schedules / `space.py` the guard of the folder, and its picture / `table.py` tables / `flow.py` the form of a flow and what is wrong with one / `engine.py` working it out / `rehearse.py` the rehearsal and the bad days / `apply.py` running, copies, undo / `desk.py` storage and the clock / `ai.py` from words to a draft / `mend.py`, `mend_en.py`, `mend_cjk.py` rules that set a draft right by reading the request again / `say_when.py` the time in a request / `words.py` texts of the language files / `samples.py` the sample office and the templates / `app.py` the web side
