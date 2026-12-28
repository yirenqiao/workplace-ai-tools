# MacroRescue manual

## What it is

Software for taking over Excel macros whose author has left and that nobody dares to touch.
Hand in an Excel file with macros and it does four things:

1. It explains the code line by line, using the names of your sheets and columns.
2. It pulls out the company's rules that are only written in the code: special customers, discount rates, closing days, how to round.
3. It turns the macro into a Python program that does the same.
4. It compares the results of old and new cell by cell. For a cell that differs it shows the line that wrote it and the rules behind it.

At the end it puts everything into a handover document (Word).
Explanation, conversion and comparison follow fixed rules, without AI. The AI only answers questions and, if you ask for it, sums up the overview once more.

Handing in a file does not run its macros.

## Start

### Windows

1. Right-click `MacroRescue-windows.zip` and choose “Extract All”.
2. Double-click `Start_MacroRescue.bat` in the new folder.
3. The browser opens and the first setup begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this software was made by one person and is not signed.

To stop, close the black window.

### First setup (once)

1. The speed of your PC is measured. The result is not sent anywhere.
2. A model (the AI itself) that fits your PC is suggested. Nothing is downloaded before you press “Download”. Models that LocalMind or another of these apps installed can be used as they are.
3. If you do not want a model, choose “Start without AI”. Everything works except questions and the summary.

## Try it in 5 minutes

Three workbooks of a made-up firm, Brackenmoor Trading Ltd, are included.

1. Open “Monthly sales summary”. You see what the macro reads and where it writes.
2. Open “Explained code”. The old code is on the left, the explanation on the right. Press “Python” to see the new program instead.
3. Open “Buried rules”. The rule “12% off, only for customer C015” (line 81) has no reason written next to it. Press “ask somebody” and write whom.
4. In “Compare with the old one”, press “Run and compare”. 66 cells were changed and all of them are the same. Below you see the lines this data says nothing about: there are no returned goods in it, and no month before the VAT rate changed in 2011.
5. On the right, choose “The result of a version with two common mistakes” and press again. 7 cells differ, and the rules behind them appear: the discount for C015 and the way of rounding.
6. In “Handover”, press “Download the handover document (Word)”.

Then look at the other two: “Invoices” sends mail, so it is explained but not started, and “Membership list” turns the 5th of October into the 10th of May (see “Risks”).

![Old against new](img/en/compare.png)

## What it does

### Handing in a file

- It reads `.xlsm` `.xltm` `.xlsb` `.xlam` `.xls` `.xla` and exported code `.bas` `.cls` `.txt` (up to 30 MB each).
- A workbook that needs a password to open cannot be read. Remove the password in Excel first.
- If a password protects the code, you are asked to confirm that the file belongs to your company and that you may look inside.

### Explained code

- The explanation uses your column headings, for example: If “Product” (column F, row i) of sheet “Sales lines” is “Returned goods”.
- To the right of the line numbers, blue marks a buried rule, yellow a risk, and red a risk to look at first.
- After a comparison, lines that the data never reached are hatched.
- “Download the Python files” gives you a ZIP with the program and the parts it needs. It runs without MacroRescue.

![Explained code](img/en/code.png)

### Buried rules

- Conditions, fixed values, numbers in formulas, rounding and dates, each with its line. A note of the author is shown as the reason. For a code such as C015 you see who it is, if the workbook tells.
- Mark each one as still valid, out of date, or to be asked, and leave a note. All of it goes into the handover document.

![Buried rules](img/en/rules.png)

### Risks

Errors that are passed over in silence, fixed folder names, rounding that is not ordinary rounding, dates that swap day and month, years that are counted wrongly, passwords in the code, names that look like typing errors, and more. The value of a password is never shown and never given to the AI. The downloaded Python, however, contains it just like the old code.

### Compare with the old one

The result of the old macro comes from one of these:

| Way | When |
|---|---|
| A file that was saved after the macro ran in Excel | Always possible. Run the macro in a copy of the workbook and save it under another name |
| Run it now in the Excel of this PC | Only on Windows with Excel, and only when every command in the macro is known. This has not been tested with a real Excel |

- The new result comes from the converted Python. You can also hand in a result file of a version that somebody else wrote.
- Excel reads and writes dates and money the way Windows is set. The new program does as a British PC does, or as a Japanese one if the code is Japanese. If the macro ran on another PC, press “Name, level and region” and choose the United Kingdom, the United States or Japan.
- For a macro that uses today's date, set “Day the old one was run” under “More settings”.
- When the macro asks something on the screen, give the same answers as with the old one.
- Tiny differences in decimals are ignored. Formulas are compared as formulas. Colours, borders and number formats are counted separately from values.
- Macros that touch things outside of the workbook (mail, printing, files, other workbooks) are not run automatically. You see which lines do so.

### Handover

Add what only people know (purpose, who is in charge, when it is run) and download the Word file. It also lists what is still open and explains every line.

### Savings

Each macro counts once for reading (“I have checked the content”), once for comparing and once for the handover document. The amount is an estimate. Set the minutes and the hourly wage to fit your company.

## AI settings

Choose in “Settings”.

| Choice | What happens |
|---|---|
| Handle everything on this PC (default) | Only the model on this PC is used |
| Decide by confidentiality | Only content in the range you allow may go to a commercial API. You see the exact text before it is sent |
| Do not use AI | Explanation, conversion, comparison and handover all work as before |

- A macro marked “confidential” is always handled by the model on this PC.
- The AI gets the explanation that the rules wrote, not your sheets. One thing in it comes from the data: when a rule looks for a code, the name that stands next to it (“C015” is “Northmere Packaging”). Numbers and sentences in its answer are checked against it.
- Other software can read the list of macros and their explanations through MCP (`http://127.0.0.1:8769/mcp`). Confidential macros are left out, and nothing can be run.

## Where the data is, and backup

Files, comparisons and notes are in this folder. You also find it at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI\macrorescue
```

- Backup: stop MacroRescue, then copy the folder.
- Remove the samples: press “Remove the samples” in “Settings”. Your own macros stay.
- The ten latest comparisons of each macro are kept.
- Your original Excel file is only copied, never changed.

## If something goes wrong

| What you see | What to do |
|---|---|
| The browser does not open | Open `http://127.0.0.1:8769/` |
| “Port 8769 is used by another program” | Start with another number, for example `Start_MacroRescue.bat --port 9769` |
| “No macros were found” | An `.xlsx` file cannot hold macros. Hand in the `.xlsm` file |
| The new program stopped half-way | You see the line. If it could not be converted, somebody has to write that line in `macro.py` |
| Almost every cell differs | Check that the workbook to start from is the one the old macro ran on |
| Only dates differ | Set “Day the old one was run”. If day and month are swapped, check “Name, level and region” |
| Cells with formulas are empty | The new program writes only the formula. Excel works it out when it opens the file |

## What it cannot do

- Not every macro can be converted. A line that cannot be converted is not guessed: you get its number, and the new program stops there. Forms, shapes, charts, pivot tables, other files and mail are not converted.
- Equal results say nothing about lines the data never reached. Those lines are shown.
- The new result is a workbook with values, formulas and formats. Macros, shapes and charts may be missing.
- Buried rules are found by the form of the code. Some may be missed. The reasons are only known to people.
- Nothing has been compared with a real Excel yet. Texts that look like dates are the least certain part.
- Excel may sort Japanese words by their reading, so the order can differ.
- With very large workbooks (hundreds of thousands of rows) the converted Python is slower than Excel.
- It is not meant for looking into other people's or other companies' macros without permission.
- It was tested on Linux and in Wine on Linux. On a real Windows, it is started once before each release; longer use there has not been tested. It has not been tested together with Excel.
