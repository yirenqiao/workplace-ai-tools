# InsightDesk AI user guide

## What it is

Ask your Excel or CSV tables questions in plain words. Write “sales by branch last month” and you get a table and a chart.
Before anything is calculated, the app says in one sentence which rows it will use and what it will calculate, so a misunderstanding shows up early.
The program calculates every figure in two different ways and compares them. The AI does not calculate.
It also makes a monthly report.

The sample data belongs to Brackenmoor Trading Ltd, a made-up British wholesaler of office and catering supplies. All its people, customers and amounts are invented.

## Start

### Windows

1. Right-click `InsightDeskAI-windows.zip` and choose “Extract All”.
2. Double-click `Start_InsightDeskAI.bat` in the extracted folder.
3. The browser opens and the first setup begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. The message appears because this is personal software without a signature.

To quit, close the black window.

### First setup (once)

1. The app checks how powerful your PC is. The result is not sent anywhere.
2. It recommends a model (the AI itself) that fits your PC. Nothing is downloaded until you press “Download”. A model installed with LocalMind or HelpDesk AI is used as it is.
3. If you do not want a model, choose “Start without AI”. Questions and the figures of the report work without AI.

## Try it in 5 minutes

The app contains two tables of the made-up company: “Sales orders” (about 8,000 rows) and “Overheads”.

1. Under “Ask your data”, press “Sales by branch last month, compared with last year”. One sentence says what will be calculated.
2. Press “Calculate”. You get a table, a chart and the note that both calculations agree.
3. Press “Which products are low in stock?”. The app says that this data has nothing about stock. It does not pretend to know.
4. Under “Data”, press “Try with a practice file”. Title lines, merged cells, dates in three styles and quantities such as “40 boxes” are tidied up, one customer written in two ways becomes one, and a subtotal that was typed in wrongly (by £100) is found.
5. Under “Monthly report”, make a report. It finds that one large customer is gone, and a row that seems to have a digit too many.

![The answer to a question](img/en/result.png)

## Functions

### Ask your data

- Write a question and press “Check the conditions”. The calculation is shown as one sentence and as a form. Change what is wrong right there.
- Say it in your own words, long or short: “Which five customers bought most in Q3?”, “average order value per rep, only Dunmere”, “orders over £500 in November”, “what share of our turnover is gloves?”, “everything except Wexcliffe, by month”. Small typing mistakes in names are repaired.
- Periods such as “last month”, “the last 6 months”, “since April”, “Q3” or “2025/26” are understood. Quarters and halves belong to the financial year, which starts in April unless you change it: Q3 is October to December. In the results a quarter is written with its months.
- A part of a name is enough: “Aisha”, “the gloves”, “Fennick”. If it fits several names (“the hotels”), all of them are taken.
- A limit counts for single rows: “orders over £500”. A limit for a sum, such as “customers who spent over £5,000”, cannot be read. The number then appears in the yellow box.
- English and Japanese are covered best; Chinese covers common expressions.
- “Compared with last year” also shows the earlier figure, the difference and the change.
- When a month that is not over is compared with a whole month, press “Compare the same days”.
- Words of the question that were not used are listed in a yellow box. Check the conditions when it appears.

![Checking before calculating](img/en/conditions.png)

### It learns the words of your company

For a word that the rules do not know, such as “couriers”, the local model is asked only one thing: which item of the table does it mean? Once you have checked the reading and calculated, the word is remembered and no AI is needed for it again.
You can see the words, and make the app forget them, under “Your words” of each table.

### See and change the SQL

Below the result you can see the SQL that was used, change it and run it. The connection is read-only, so the data cannot change whatever you write. Results of changed SQL are not calculated a second time.

### Using the result

- “Export to Excel”: totals and differences are written as formulas.
- “Save”: one click next time, and it becomes part of the monthly report.
- “This helped”: counts towards the savings.

### Data

- Excel (.xlsx, .xlsm), CSV and TSV files, up to 30 MB and 300,000 rows each.
- Title and comment lines, merged cells, repeated headers and total rows are tidied up, and so are dates in different styles, amounts such as “£1,250.00” or “(£96.00)” and quantities such as “12 boxes”. Different spellings of one name (“Fennick & Pask”, “FENNICK AND PASK LTD”) become one. You see every change and can undo some of them.
- 03/11/2026 is 3 November in Britain and 11 March in America. All dates of the column decide together which it is. If none of them tells, the day is read first, and the app says so.
- The currency is taken from the signs in the file (£, $, €, 円). Without a sign it is the currency of the settings. You can change it on the page of the table.
- Written totals are added up again from the rows and compared.
- Add the next month to a table with the same columns. Adding the same content twice is stopped.
- Gross profit, gross margin, average selling price, average order value and sales per customer are there at once if the table has the columns for them. “Add a calculation” makes your own ratios and differences.

![Tidying up a table](img/en/clean.png)

### Monthly report

- Choose the data and the month. You get the comparison with the month before and the same month last year, the total of the financial year, the trend and the breakdowns.
- “What moved the result” calculates every item and lists the branch, product or customer that changed the most.
- “Doubtful figures” lists rows that look entered twice, rows that seem to have a digit too many, empty cells and months that are not over.
- The summary is a draft by the AI. Sentences whose figures or names do not match the calculated facts are left out, and you can see them. Point at the number behind a sentence to see its fact.
- The data does not show reasons. Guesses of the AI stand in a separate box. Confirm them before use and remove what is wrong.
- You can edit the text. Figures typed by hand are compared with the facts as well, and marked if they are not there.
- Print it, save it as PDF, or export it to Excel with formulas.

![The monthly report](img/en/report.png)

### Savings

Only figures marked as helpful, tables that were tidied up and stored, and reports marked as checked are counted. The amount is an estimate. Set the minutes and the hourly wage for your company.

## AI settings

Choose under “Settings”. Whatever you choose, InsightDesk AI never sends words about your data outside and never uses a commercial API.

| Choice | What happens |
|---|---|
| Process in-house only (default) | The model on this PC reads unknown words and drafts the report text |
| Do not use AI | Fixed rules read the question. The report lists the calculated facts |

The model receives the names of the columns, some of the words in the table, the question and the facts of the report. It never receives rows.

The first month of the financial year can be changed under “Settings” (default: April).

## Where the data is, and backup

Tables, reports, logs and models are all in this folder. It is also shown at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI
```

- Backup: quit InsightDesk AI, then copy the folder. The `models` folder is large and can be left out.
- Remove the sample: press “Remove the sample” under “Settings”. Your own tables stay.
- Start over: press “Clear everything and start over”. Only the sample is left, so you can practise again.
- Delete everything: delete this folder and the extracted folder.

## When something goes wrong

| What you see | What to do |
|---|---|
| The browser does not open | Open `http://127.0.0.1:8768/` |
| Port 8768 is used by another program | Start with another number: `Start_InsightDeskAI.bat --port 9768` |
| The figure is not what you expected | Read the sentence before calculating and check the period, the conditions and the figure. Words in the yellow box are not part of it |
| “This data has nothing about …” | There is no such column. Add another table or ask differently |
| A column of numbers became “Text” | It contains words such as “tbc”. Correct the original table and add it again |
| The table cannot be added | Only a table with the same columns can be added to another |
| The report has no text yet | The model is being loaded. Wait a moment; the figures are ready already |
| Not enough free memory | Close other programs, or quit LocalMind and HelpDesk AI |

## What it cannot do

- It does not always read a question correctly. Always read the sentence that is shown before calculating.
- Calculating twice finds mistakes in the calculation, not a misread question or errors in the original data.
- A question on the screen cannot join two tables (such as sales minus costs). SQL can.
- It does not forecast. It only adds up what has happened.
- It does not know why something changed, only where.
- It reads the values of an Excel file. Formulas, charts and macros are not kept, and the old .xls format cannot be read.
- There is no login and no user rights. This version is for trying on one PC.
- It was checked on Linux and on Wine under Linux. On a real Windows, it is started once before each release; longer use there has not been tested.
