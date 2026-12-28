# FlowForge AI

**Office automation that shows you what will happen before it runs.** You describe in your own words the file sorting, table totals or notices that you repeat every day, week or month, and they become a "flow". Before any file moves, the app lists what will change and how, and **runs only what you have approved**. You can undo it after the run.

The interface and the sample folder are in English, Japanese and Chinese, and you can write your requests in all three languages.

日本語: [README.ja.md](README.ja.md)

![Take a look: the list of what would change, with the buttons "Run exactly this" and "Call it off"](docs/img/en/look.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> The draft of the AI can be wrong. That is why there is a rehearsal and a look at the real folder. Always read the list before you approve.

## What it does

1. **You ask in words.** For example: "Look in the stock list for items where the stock is below the reorder point. If there are any, draft an order mail. If not, tell me." This becomes a diagram of the flow. You can write in Japanese, Chinese or English. Each step shows **which of your words it came from**. A step that is not in your text gets a mark ("Not in your words"), and a wish that the app cannot fulfil is named ("This app cannot do").
2. **Rehearses with made-up files.** The app makes fictional files that suit the flow, really runs it, and shows the folder before and after. It tries undo as well.
3. **Tries bad days in advance.** It shows what happens on days like these: "No file has arrived", "A file of that name exists", "One table has another heading", "A word stands where a number should be", "Run again the next day".
4. **Takes a look at the real folder.** The real folder is only read. You get a list of which file goes where, with which name and which contents.
5. **Runs only what you approved.** If even one file has changed since the look, nothing runs, and you see the new list.
6. **Undoes a run.** Backup copies are made before anything is touched. If a run fails on the way, everything is put back. For 30 days you can also undo a run later.
7. **Shows why it stopped, and how to fix it.** For example, it says: There is no column "Stock". There are: … With this message comes the button **Use the column "In stock"**.

![A flow: five kinds of steps from choosing files to a mail draft or a notice, and the settings of one step](docs/img/en/flow.png)

## Running it

Windows: extract the zip file and double-click `Start_FlowForgeAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/10-flowforge
```

```bash
python -m flowforge
```

The browser opens `http://127.0.0.1:8774/`. The sample folder of a fictional company and 3 flows are included.

## Measured results

### Making a flow from words (the draft of the AI)

**From requests it had never seen, the AI made a flow that could be used as it was in 12 of 30 cases.** That is why there is a rehearsal, a look and an approval. The draft of the AI cannot be used without checking it.

A generative AI that had not seen this program wrote the requests and the correct results (which file is where, how many rows a table has, and what the totals are). What counts is not the look of the flow, but **whether the folder after the real run is exactly the same as the correct result**. A single difference counts as wrong.

| | First 30 requests | Second 30 requests (other, new ones) |
|---|---|---|
| Correct | 10 | **12** |
| Japanese / Chinese / English | 4/18, 3/6, 3/6 | 6/18, 5/6, 1/6 |
| Easy / medium / hard | 7/8, 1/12, 2/10 | 5/8, 3/12, 4/10 |
| Wrong, but it stops by itself before anything runs | 4 of 20 | 5 of 18 |
| Wrong, but the app says "Perhaps missing from the flow" | 7 | 5 |
| Wrong, and **you only notice if you read the list** | 9 | **8** |
| Time for one request | 24 to 160 seconds (median 52) | 29 to 188 seconds (median 63) |

- Both were measured **only once**, after the program was final. The weaknesses found in the first measurement were turned into rules, and the second measurement used 30 other requests.
- Most requests are long texts with two or more conditions or branches (the requests are in [`tests/cases`](tests/cases/)). The 4 example requests on the screen lead to a flow with the same result as the template in all three languages (sometimes the line with the total is missing).
- The weaknesses found in the second measurement were fixed too. With the same texts and the same answers of the model, 58 of the 60 are now correct. **This number was measured after seeing the answers, so it does not show how well the app handles new requests. The version after these fixes has not been measured with new requests.**
- The notice "Perhaps missing from the flow" can also appear for a correct flow (7 of 22).
- Model: Qwen3.5 4B (runs only on a PC inside the company), on a cloud computer without a GPU (4 cores, 15.7 GB of memory), measured on December 27, 2026. The large models of commercial APIs have not been measured.

You can repeat the same measurement with `python apps/10-flowforge/scripts/quality.py test2`.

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
- **Tables are read the way companies write them.** This includes a title above the headings, a last row with the total (`合計`), `1,200円` (1,200 yen), `△300` (a Japanese way to write minus 300), full-width digits, codes such as `00123`, and the older Japanese and Chinese text encodings Shift_JIS and GBK.
- **The program does the calculations.** Numbers of days, dates and totals are not left to the AI.
- **At the set time, it only takes a look.** Then it waits for your approval. For times missed while the app was not running, it takes a look only once.

### What the AI does

It only drafts flows. The errors of a small model follow clear patterns: it mixes up copy and move, reads "not needed" as "delete", turns a comparison the wrong way round, or stops halfway. So **the draft is not trusted as it is. The program compares it with your text and corrects it.**

- The set time (「毎週月曜の8時半」, every Monday at 8:30; 「每月最后一天18点」, the last day of each month at 18:00; "every Friday at 5pm") is read by the program, not by the AI.
- Comparisons such as "stock below the reorder point" and totals such as "total the amount per shop" are checked against the text and the headings of the table.
- If the text does not say "delete" or "clear away", steps that delete are removed.
- If a file that should be made is missing, the AI has to write the draft once more. If something is still missing, the app says "Perhaps missing from the flow".

The AI gets your text, the names of folders, some of the file names, and the headings of tables. **It does not get the contents of files.** Normally only the model inside the company is used. If you set up a commercial API, the app judges how confidential the text is, hides personal data, and shows you the text for confirmation before it sends anything.

If the AI is not available, the app shows the reason and offers the templates closest to your text.

### Relation to an earlier work

The calculation of schedules (cron), the validation of flows and the layout of the diagram were taken from the author's earlier work [FlowForge](https://github.com/yirenqiao/1219) (a workflow engine for developers, written in Go). Running shell commands was left out on purpose. The details are in the [design document](docs/design.md) (in Japanese).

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
- the texts in the three languages
- every operation on the screen (PC and phone sizes)
- that typed text is not lost when saving is slow

## What it cannot do

- **More than half of the AI drafts are wrong**, as measured above. If you approve without reading the list, the wrong flow runs. Short texts with one thing per sentence lead to fewer errors. For a long request, it is safer to start from a template.
- It cannot send mail or chat messages, print, operate other programs or web pages, or run commands. For mail, it only makes a draft file.
- **It cannot run automatically without approval.** This was left out on purpose. At the set time it only takes a look. If this software is not running, it does not take a look either.
- It cannot read the contents of PDF files and pictures, old Excel files (.xls), or files with a password.
- Tables are written to a new file with their values only. Colours, borders, charts, macros and formulas are lost. In an Excel file, only the first visible sheet is read.
- It cannot yet match two tables by a code (a join like VLOOKUP).
- It does not handle more than 2,000 changes in one run, or folders with more than 5,000 files.
- "Weekdays" means Monday to Friday. Public holidays are not considered.
- The backup copies need free space on the disk.
- It has not been tested yet with network folders, or with folders that are synchronized with OneDrive or similar services.
- It is made for one person on one PC. There is no function for a separate person who approves.
- The Windows version has only been checked with Wine on Linux: start, rehearsal, look, run and undo (one Windows function that Wine does not have was replaced by a substitute). **The check on a real Windows is still to be done.**

## Sources and licence

- The libraries and their licences are listed in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md). Nothing was added for this app (tables are read and written with openpyxl, MIT).
- The code and texts are under Apache-2.0. This is a personal project, and most of the code was written with generative AI.
