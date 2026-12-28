# FlowForge AI

**Office automation that shows you what will happen before it runs.** You describe in your own words the file sorting, table totals or notices that you repeat every day, week or month, and they become a "flow". Before any file moves, the app lists what will change and how, and **runs only what you have approved**. You can undo it after the run.

The interface is in English, Japanese and Chinese, and you can write your requests in all three languages. The sample office, Brackenmoor Trading Ltd, is invented and in English.

![Take a look: the list of what would change, with the buttons "Run exactly this" and "Call it off"](docs/img/en/look.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#flowforge"><img src="docs/intro.en.png" width="440" alt="Video: FlowForge AI in 45 seconds"></a>

Video: [FlowForge AI in 45 seconds](https://yirenqiao.github.io/workplace-ai-tools/#flowforge), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> The draft of the AI can be wrong. That is why there is a rehearsal and a look at the real folder. Always read the list before you approve.

## What it does

1. **You ask in words.** For example: "Every Monday at 8:30, look in the Stock list for items where In stock is below Reorder level. If there are any, draft an order email; if not, tell me." This becomes a diagram of the flow. Each step shows **which of your words it came from**. A step that is not in your text gets a mark ("Not in your words"), and a wish that the app cannot fulfil is named ("This app cannot do").
2. **Rehearses with made-up files.** The app makes fictional files that suit the flow, really runs it, and shows the folder before and after. It tries undo as well.
3. **Tries bad days in advance.** It shows what happens on days like these: "No file has arrived", "A file of that name exists", "One table has another heading", "A word stands where a number should be", "Run again the next day".
4. **Takes a look at the real folder.** The real folder is only read. You get a list of which file goes where, with which name and which contents.
5. **Runs only what you approved.** If even one file has changed since the look, nothing runs, and you see the new list.
6. **Undoes a run.** Backup copies are made before anything is touched. If a run fails on the way, everything is put back. For 30 days you can also undo a run later.
7. **Shows why it stopped, and how to fix it.** For example, it says: There is no column "Stock". There are: … With this message comes the button **Use the column "In stock"**.

![A flow: five kinds of steps from choosing files to an email draft or a notice, and the settings of one step](docs/img/en/flow.png)

## Running it

Windows: extract the zip file and double-click `Start_FlowForgeAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/10-flowforge
```

```bash
python -m flowforge
```

The browser opens `http://127.0.0.1:8774/`. The folder of the fictional company and 3 flows are included.

## Measured results

### Making a flow from words (the draft of the AI)

**From 60 English requests it had never seen, the AI made a flow that could be used as it was in 40 cases.** That is why there is a rehearsal, a look and an approval. The draft of the AI cannot be used without checking it.

The requests are about the sample office. They were written by a generative AI that had not seen this program or its rules, together with the correct results (which file is where, which rows a table has, what a notice says). What counts is not the look of the flow, but **whether the folder after the real run, the notices and the set time are as expected**. A single difference counts as wrong.

| | First 60 requests (set B) | 60 other requests, after repairs (set C) |
|---|---|---|
| Correct | 35 | **40** |
| Easy / medium / hard | 15 of 20, 15 of 24, 5 of 16 | 17 of 20, 16 of 24, 7 of 16 |
| Wrong, but it stops by itself before anything runs | 9 of 25 | 3 of 20 |
| Wrong, but the draft carries a remark ("Not in your words", "Perhaps missing from the flow") | 1 | 6 |
| Wrong, and **you only notice if you read the list** | 15 | **11** |
| Correct, but with a remark that was not needed | 3 | 12 |
| Time for one request | 16 to 307 seconds (median 53) | 24 to 147 seconds (median 53) |

- Each set was run **only once**, with rules that were final at that time. After set B the general causes of its errors were repaired, and remarks were added for parts of a request that the flow does not show. Set C, by another writer, then measured the repaired version. Nothing in the rules was changed after set C.
- A small model does not answer in exactly the same way every time: a second run of set C, after all apps had been put together, gave 39 of 60.
- While the rules were made, 60 requests of a set of their own (set A) and 136 requests written together with the rules were used. Results on those, and on set B after the repairs, say nothing about new requests, so they are not given here.
- What went wrong most often in set C: a file or folder with the wrong name or in the wrong place (7 of 20), tables that need two figures per group, such as the total and the number (6), and requests with several orders for different files (4).
- 8 of the 60 requests in set C also ask for something that the app cannot do. It said so in 7 of them, and 6 of the 8 drafts were right as a whole.
- The 8 example requests of the app (4 of them are shown on the screen) lead to the same result as the template in all three languages. The rules had been made with them.
- Computer: GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU). Model: Qwen3.5 4B, which runs only on the computer itself. Date: 28 December 2026. The large models of commercial APIs have not been measured.

Requests in Japanese and Chinese have a prompt and rules of their own, which did not change with the English edition. In the last run with 30 new requests (18 Japanese, 6 Chinese, 6 English, 27 December 2026), 12 were correct.

You can repeat the measurement with `python apps/10-flowforge/scripts/quality.py en_c` (or `en_b`). The requests are in [`tests/cases`](tests/cases/).

### Running a flow (no AI)

The 8 templates and the flows edited on the screen do not use AI. The tests in the table below confirm that the look and the run give the same result.

## Safety

The worst thing an automation tool can do is to do something other than what you asked, without telling you. The tests check the following.

| Rule | How it was checked |
|---|---|
| It does not touch anything outside the chosen folder | 24 cases of names that lead outside, such as `../`, absolute paths, drive letters, network shares, reserved names and links. Also the case where a folder is replaced by a link after the approval |
| It runs no commands and does not connect to the outside | There are only 15 kinds of steps. A test reads the source code and checks that it contains no code that runs commands, uses the network or calls `eval` |
| It does what it showed | 300 flows were generated at random. In the 224 that had something to do, the list from the look matches the folder after the run |
| Nothing runs without approval | Not rehearsed, not approved, contents changed after the approval (4 ways), only the set time has come, or another program asked for it. In none of these cases does a file move |
| It goes back to the original state even if it stops in the middle | A flow with all kinds of steps was killed at every single step, before and after the file change. At the next start, contents and modification times are as before |
| It can be undone | After undoing these 224 flows, every byte is as before. A file that a person changed later is not overwritten. It stays, and the app tells you |

## How it works

```
Your words ──→ draft of the AI ──→ checked by the program ───┐
               (Do the quoted words stand in the text?       │
               Do the columns and folders exist? Does it     │
               delete although the text does not say so?)    │
                                                             │
Templates, editing on the screen ────────────────────────────┤
                                                             ▼
                                         Flow (a diagram of 15 kinds of steps)
                                                             │
                                                             ▼
               Calculated on a "copy" of the folder (nothing is written to the real one)
                 ├─ 1 Rehearse: made-up files + bad days
                 └─ 2 Take a look: the real folder ──→ list of what to do (with a hash)
                                                             │
                                                             ▼  a person approves
               3 Calculate again, and run only if the hash is the same
                                                             │
                                                             ▼
               Backup copies + a record of each change ──→ undo
```

- **First calculate everything, then move files.** Most reasons for a failure on the way are found before anything moves. You do not have to add clean-up steps to a flow.
- **Tables are read the way companies write them.** This includes a title above the headings, a last row with the total, `£1,200.50`, `(300)` for minus 300, `14/12/2026` and `14 Dec 2026` (the day comes first), codes such as `00123`, and the text encoding that Excel uses for a plain CSV on a British PC. Japanese and Chinese ways of writing numbers and dates and their older text encodings are read too.
- **The program does the calculations.** Numbers of days, dates and totals are not left to the AI.
- **At the set time, it only takes a look.** Then it waits for your approval. For times missed while the app was not running, it takes a look only once.

### What the AI does

It only drafts flows. The errors of a small model follow clear patterns: it mixes up copy and move, reads "not needed" as "delete", turns a comparison the wrong way round, looks for a customer in the wrong column, or stops halfway. So **the draft is not trusted as it is. The program compares it with your text and corrects it.**

- The set time ("every weekday at half past eight", "twice a day at 9 and 4", "on the 1st and 15th of the month", "on the last working day of the month") is read by the program, not by the AI. A rhythm that it has no plan for, such as "every other Friday", is named and not turned into every Friday.
- Comparisons such as "In stock is below Reorder level" and totals such as "add up the Amount for each Branch" are checked against the text and the table. To do this, the program looks into the tables on this computer. The AI never gets their contents.
- Wishes that no step can fulfil (sending, Slack, printing, deleting for good) are found by the program as well, not only by the AI.
- If the text does not say "delete" or "clear away", steps that delete are removed.
- If a file that should be made is missing, the AI has to write the draft once more.
- At the end an English draft is held against the request once more, and worked out on a picture of the real folder. A figure, a file name, a second time or an "otherwise" that the flow does not show is listed as "Perhaps missing from the flow". This finds only a part of the errors.

The AI gets your text, the names of folders, some of the file names, and the headings of tables. **It does not get the contents of files.** Normally only the model inside the company is used. If you set up a commercial API, the app judges how confidential the text is, hides personal data, and shows you the text for confirmation before it sends anything.

If the AI is not available, the app shows the reason and offers the templates closest to your text.

### Relation to an earlier work

The calculation of schedules (cron), the validation of flows and the layout of the diagram were taken from the author's earlier work [FlowForge](https://github.com/yirenqiao/1219) (a workflow engine for developers, written in Go). Running shell commands was left out on purpose. The details are in the [design document](docs/design.md).

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/10-flowforge/tests
```

Besides the rules under "Safety", the tests check:

- the validation of flows
- the reading of tables and numbers
- the calculation of schedules
- the reading of English, Japanese and Chinese requests
- the texts in the three languages
- every operation on the screen (PC and phone sizes)
- that typed text is not lost when saving is slow

## What it cannot do

- **About one draft of the AI in three is wrong** (20 of 60, for long requests 9 of 16), as measured above. More than half of the wrong ones carry no warning. If you approve without reading the list, the wrong flow runs. Short texts with one thing per sentence lead to fewer errors. For a long request, it is safer to start from a template.
- It cannot send email or chat messages, print, operate other programs or web pages, or run commands. For email, it only makes a draft file.
- **It cannot run automatically without approval.** This was left out on purpose. At the set time it only takes a look. If this software is not running, it does not take a look either.
- It cannot read the contents of PDF files and pictures, old Excel files (.xls), or files with a password.
- Tables are written to a new file with their values only. Colours, borders, charts, macros and formulas are lost. In an Excel file, only the first visible sheet is read.
- It cannot yet match two tables by a code (a join like VLOOKUP).
- It does not handle more than 2,000 changes in one run, or folders with more than 5,000 files.
- "Weekdays" and "working days" mean Monday to Friday. Bank holidays are not known.
- It cannot run every other week, on the first Monday of the month, once a quarter or whenever a file arrives. Two times on one day need the same minutes (9:30 and 16:30).
- The backup copies need free space on the disk.
- It has not been tested yet with network folders, or with folders that are synchronized with OneDrive or similar services.
- It is made for one person on one PC. There is no function for a separate person who approves.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published. Rehearsal, look, run and undo were only checked with Wine on Linux (one Windows function that Wine does not have was replaced by a substitute). **Try it with copies of your files first.**

## Sources and licence

- The libraries and their licences are listed in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md). Nothing was added for this app (tables are read and written with openpyxl, MIT).
- The code and texts are under Apache-2.0. This is a personal project, and most of the code was written with generative AI.
