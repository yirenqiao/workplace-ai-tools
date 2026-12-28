# MacroRescue

**Take over Excel macros whose author has left the company and that nobody can change any more.** MacroRescue explains the code line by line, converts it to Python, and compares the results of the old and the new version cell by cell. For each cell that differs, it shows the line and the rule behind it.

The interface and the explanations are in English, Japanese and Chinese. The three sample workbooks belong to a made-up British firm, Brackenmoor Trading Ltd.

![Comparison of the old and the new version: 7 cells differ, grouped by the line that wrote them](docs/img/en/compare.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#macrorescue"><img src="docs/intro.en.png" width="440" alt="Video: MacroRescue in 51 seconds"></a>

Video: [MacroRescue in 51 seconds](https://yirenqiao.github.io/workplace-ai-tools/#macrorescue), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

## What it does

1. **Explains each line.** The explanation uses the names of your sheets and column headings. The code `ws.Cells(i, 6).Value = "Returned goods"` becomes: If “Product” (column F, row i) of sheet “Sales lines” is “Returned goods”. You can read it in English, Japanese or Chinese.
2. **Finds buried rules.** These are company rules that are written only in the code, such as "12% off, only for customer C015", "the sales month closes on the 25th" or "exact halves are rounded to the even side". Each rule is listed with its line number. If the workbook tells who a code is, the name stands next to the rule (“C015” is “Northmere Packaging”). If no reason is written in the code, the rule goes into the handover document as a question to ask somebody.
3. **Converts the macro to Python.** The conversion follows fixed rules. The AI does not write the code. If a line cannot be converted, the app does not guess. It shows the line number, and the new program stops there. Excel reads and writes dates and money the way Windows is set (04/05/2026 is 4 May in Britain and April 5 in the United States), so the new program does the same. It takes a macro for a British one unless its code is Japanese; you can choose the United Kingdom, the United States or Japan.
4. **Compares cell by cell.** It compares the result of the old version with the result of the new one. For each cell that differs, it shows the line that wrote it and the rules related to the value.
5. **Shows the lines that did not run.** Even when all cells are the same, a line that this data never reached is not proven correct. The app lists those lines.
6. **Writes a handover document (Word).** It contains how to run the macro, the rules, the risks, the result of the comparison, and what is still open.

![List of buried rules, each with its line number and the reason, if one is written](docs/img/en/rules.png)

## Running it

Windows: extract the zip file and double-click `Start_MacroRescue.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/05-macrorescue
python -m macrorescue
```

The browser opens `http://127.0.0.1:8769/`. Three workbooks of a fictional company are included, so you can try it at once.

## Measured results

**Conversion.** Generative AIs that had not seen the program wrote 50 macros of the kind found in British firms (3,286 lines: petty cash, aged debtors, VAT, timesheets, CIS returns and so on), with workbooks and the correct results. 8 of the 50 touch things outside the workbook, and the app has to refuse to run them. Measured on 28 December 2026 on a cloud computer without a GPU (4 cores, 15.7 GB of memory).

| | Set B: 20 macros, run once with the finished program |
|---|---|
| The new version gave the same result in every cell (values and formulas) | 14 of 17 (82%) |
| Stopped and showed the line number | 3 |
| Ran to the end with a different result | 0 |
| Macros that touch things outside the workbook (mail, printing, files): noticed and not run | 3 of 3 |

- The other 20 macros (set A) were for tuning. Before any tuning, 15 of 17 were the same; the other 2 stopped with a line number.
- The three stops of set B were then repaired: a variable that `On Error Resume Next` leaves empty, a `GoTo` back over another label, and the last arguments of `TextToColumns`. The repaired version was run once on 10 new macros (set C): 7 of 8 were the same. The eighth ran into the time limit of 3 minutes, because the computer was busy with other work. With the same program it was the same when it ran again alone (28 seconds). Both macros with outside effects were noticed.
- In all macros that were the same, the number formats, colours and borders were the same too. For those there was no second opinion (see below), so this says less.

**About the "correct results" themselves**: nothing was run in a real Excel. The AIs that wrote the macros worked out the results with separate Python programs and compared them with LibreOffice set to British dates. LibreOffice differs from Excel in places, and lacks some commands. Where the two disagreed, the expected result rests on what the writer knows about Excel. In addition, the tests hold 256 expressions such as `CDate("04/05/2026")` or `Format(1234.5, "Currency")` with the value that VBA should give. 171 of them were compared with the documentation of VBA. Of the 85 newer ones about regional settings, only `IsDate` and `WeekdayName` were looked up again; the others rest on knowledge of VBA. Of the 232 for a British Excel, 180 give the same in LibreOffice, 36 differ there, and 16 could not be run there.

**When the AI wrote the code directly**: Qwen3.5 4B got the 17 macros of set B with the column headings, and had to write the Python itself. None of the 17 was right: 15 programs stopped with an error, and 2 made a workbook with wrong cells. One macro took between 1.7 and 13.5 minutes on GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU). A larger model should do better, but its output would also have to be checked cell by cell.

**Answers to questions** (Qwen3.5 4B, same GitHub machine): another generative AI, which had read only the three sample macros, wrote 24 questions with the correct answers. 12 were for tuning (9 of 12 right at the end), and 12 were asked once with the finished program.

- By a strict check (every figure and name of the correct answer has to be there, and what the code does not say must be answered with "Not found"), 7 of 12 were right.
- Read again with the help of generative AI, 8 of 12 were right. 2 came to the right figure or conclusion with a wrong reason (for example that VAT is worked out for each sale, not for the customer's total). 1 was wrong: it did not count the years from 2017 to 2027. For 1 the app showed no answer, because it could not confirm it.
- One answer took 56 to 71 seconds. So check an answer against the lines it names; the explanation without AI is the safer part.

**Japanese macros**: 40 Japanese macros are still in the tests, and 34 of the 34 with an expected result are the same. The app was tuned with them, so this does not show how it does with unseen ones.

## How it works

```
Excel file (its macros are not run at this point)
  │
take out the macros ─ parse the code
  │
  ├─ explanation of each line, buried rules, risks (fixed rules only, no AI)
  │
  ├─ convert to Python ─ run on a copy, in a separate process ─┐
  │                      (records which line wrote which cell) ├─ compare cell by cell
  │  file with the result of running the macro in Excel ───────┘    │
  │                                                                 └─ from each differing cell
  │                                                                    to its line and rules
  └─ summary of the purpose, answers to questions
     (AI: reads only the explanation made by the rules, with the name that
      stands next to a code in the data; its answers are checked)
```

- **Why the AI does not convert the code**: see above how a small model did. With a large model, the work of checking the result would remain. Fixed rules always give the same result for the same code, and always show what they could not convert.
- **The converted program** keeps the order and the names of the original code. Each line ends with the original line number. The part that behaves like VBA (`vba_runtime.py`) was written for this app on top of openpyxl. It follows VBA in rounding, comparing text with numbers, empty cells, `End(xlUp)`, sorting, how formulas shift, British, American and Japanese dates, and more.
- **Protection against files made by others**: someone could change a module name, for example, to hide commands in the converted program. To prevent this, the app cleans the names. Just before running, it also checks that the program contains only the allowed parts. Tests feed it many damaged files to confirm that it does not stop working.
- **Check before running in Excel**: the app uses a list of what is allowed, not a list of what is forbidden. It runs a macro only if every command is known to stay inside the workbook. If there is even one unknown command, it does not run the macro in Excel.
- **Finding the line behind a cell**: while the converted program runs, the app links each cell it writes to a line number. It keeps this link even when sorting moves the cell. From there it follows variables, columns and functions back to the related rules.
- **Reading the macros**: this part was written for this app from the public Office specifications (MS-OVBA, MS-CFB). The widely used oletools is not included, because its package contains GPL files and depends on GPL packages. It was used only during development, to check the results.
- For parsing the code, the existing antlr4-vba-parser was also tried. It took 25.8 seconds for 28 lines, so a new parser was written. The new one takes 0.003 seconds for the same lines.
- Other software can read the list of macros and their explanations through MCP (`/mcp`). It cannot run them.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/05-macrorescue/tests
python apps/05-macrorescue/scripts/quality.py          # measures how many of the 50 British macros match
```

The tests check:

- the values of 256 expressions, 122 common ways of writing code, and the results of the 90 macros (50 British, 40 Japanese)
- that macros that touch things outside the workbook are not run
- that a password written in the code is never shown on the screen, to the AI or through MCP
- that the program stops at an unknown command
- that a macro that never ends is stopped
- that the texts in the three languages are complete
- every operation on the screen

You can make the sample workbooks again with `scripts/make_samples.py` (needs XlsxWriter and LibreOffice).

## What it cannot do

- It cannot convert every macro. It does not convert input forms, shapes, charts, pivot tables, conditional formatting, classes, external files or mail. The new program stops at that line.
- It has not yet been run with a real Excel. The function "Run it now in the Excel of this PC" and the correctness of the conversion still have to be checked with Excel.
- Even if the results are the same, lines that the test data did not reach are not proven correct.
- The result of the new version may lose macros, shapes and charts. The app only writes formulas. Their values are calculated when you open the file in Excel.
- The summary and the answers of the AI can be wrong. Look at the result of the check, and at the explanation with line numbers below it. The overview sentences are made by rules, not by the AI.
- It does not copy the error that VBA gives when a number is too large (an Integer goes only up to 32,767).
- Whether a text such as "25/12/2026" that a macro puts into a cell becomes a date in Excel could not be checked. The app takes it for 25 December; the risk list points such lines out.
- The order of sorted Japanese text can differ, because Excel sorts by the reading of the characters.
- With workbooks of several hundred thousand rows, or many formulas over whole columns, it is much slower than Excel.
- The automated tests, except those of the screen, also pass on a real Windows (GitHub Actions). The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux.
