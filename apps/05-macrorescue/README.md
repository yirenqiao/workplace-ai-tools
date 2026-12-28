# MacroRescue

**Take over Excel macros whose author has left the company and that nobody can change any more.** MacroRescue explains the code line by line, converts it to Python, and compares the results of the old and the new version cell by cell. For each cell that differs, it shows the line and the rule behind it.

The interface and the explanations are in English, Japanese and Chinese. The sample workbooks are Japanese.

日本語: [README.ja.md](README.ja.md)

![Comparison of the old and the new version: 12 cells differ, grouped by the line that wrote them](docs/img/en/compare.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **Explains each line.** The explanation uses the names of your sheets and column headings. The code `ws.Cells(i, 6) = "返品"` becomes: If “商品” (column F, row i) of sheet “売上明細” is “返品”. (In English: if the product in the sales list is "returned goods".) You can read it in Japanese, Chinese or English.
2. **Finds buried rules.** These are company rules that are written only in the code, such as "12% off, only for customer T015", "the month closes on the 20th" or "exact halves are rounded to the even side". Each rule is listed with its line number. If no reason is written in the code, the rule goes into the handover document as a question to ask somebody.
3. **Converts the macro to Python.** The conversion follows fixed rules. The AI does not write the code. If a line cannot be converted, the app does not guess. It shows the line number, and the new program stops there.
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

Measured on December 23, 2026, on a cloud computer without a GPU (4 cores, 15.7 GB of memory).
A generative AI that had not seen the program wrote 40 macros of the kind a Japanese company might have (2,100 lines in total), and the workbooks with the correct results (for 34 of them; the other 6 touch things outside the workbook, and the app has to refuse to run them). 20 macros were used for tuning during development. The other 20 were used only once, at the end.

**Result of that one final run** (the 20 macros not used for tuning):

| | Result |
|---|---|
| The new version gave the same result in every cell | 12 of 17 (71%) |
| Stopped and showed the line number, because of a line it could not convert or an error | 4 |
| Ran to the end, but the result was different (the cell-by-cell comparison shows this) | 1 |
| Macros that touch things outside the workbook (mail, printing, reading or writing files): noticed and not run | 3 of 3 |

- After fixing the errors found in these 5 macros, all 34 macros match, including the ones used for tuning. This number was measured after the fixes, so it does not show how well the app handles macros it has never seen.
- One of the fixed errors: when one line contained two `If` statements, the app skipped the next line. To prevent this from happening again, the app now checks every time whether it skipped a line, and shows it on the screen if it did.

**When the AI wrote the code directly** (Qwen3.5 4B got the same macros and the column headings, and had to write Python): 8 of the final 20 macros were tried, once each. All 8 programs stopped with an error, and none produced a result workbook. Each took between 2 and 18 minutes. A larger model should give a different result, but its output would also have to be checked cell by cell.

**Answers to questions** (Qwen3.5 4B, 10 questions about the sample macros, written by the author): 9 answers were correct. 1 was partly wrong (it said that returned goods get no discount). One answer takes 16 to 49 seconds. The questions are the author's own and there are only a few, so this is only a rough guide.

**About the "correct results" themselves**: the correct results of the 40 macros do not come from a real Excel. They were made with separately written Python and checked by running the macros in LibreOffice. The values of 171 expressions were compared with both the VBA specification and LibreOffice. Wherever the two disagreed, it was LibreOffice that differed from the VBA specification (for example, `CInt(2.5)` is 2, but LibreOffice returns 3).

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
     (AI: reads only the explanation made by the rules, and its answers are checked)
```

- **Why the AI does not convert the code**: when a small model wrote the code, none of the programs worked, as shown above. With a large model, the work of checking the result would remain. Fixed rules always give the same result for the same code, and always show what they could not convert.
- **The converted program** keeps the order and the names of the original code. Each line ends with the original line number. The part that behaves like VBA (`vba_runtime.py`) was written for this app on top of openpyxl. It follows VBA in rounding, comparing text with numbers, empty cells, `End(xlUp)`, sorting, how formulas shift, and more.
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
python apps/05-macrorescue/scripts/quality.py          # measures how many of the 40 macros match
```

The last command measures how many of the 40 macros match.

The tests check:

- the values of 171 expressions, 104 common ways of writing code, and the results of the 40 macros
- that macros that touch things outside the workbook are not run
- that a password written in the code is never shown on the screen, to the AI or through MCP
- that the program stops at an unknown command
- that a macro that never ends is stopped
- that the texts in the three languages are complete
- every operation on the screen

You can make the sample workbooks again with `scripts/make_samples.py` (needs XlsxWriter and LibreOffice).

## What it cannot do

- It cannot convert every macro. It does not convert input forms, shapes, charts, pivot tables, classes, external files or mail. The new program stops at that line.
- It has not yet been run with a real Excel. The function "Run it now in the Excel of this PC" and the correctness of the conversion still have to be checked with Excel.
- Even if the results are the same, lines that the test data did not reach are not proven correct.
- The result of the new version may lose macros, shapes and charts. The app only writes formulas. Their values are calculated when you open the file in Excel.
- The summary and the answers of the AI can be wrong. Look at the result of the check, and at the explanation with line numbers below it. The overview sentences are made by rules, not by the AI.
- It does not copy the error that VBA gives when a number is too large (an Integer goes only up to 32,767).
- The order of sorted Japanese text can differ, because Excel sorts by the reading of the characters.
- With workbooks of several hundred thousand rows, it is slower than Excel.
- The automated tests, except those of the screen, also pass on a real Windows (GitHub Actions). The double-click version has only been checked with Wine on Linux. The check on a real Windows is still to be done.
