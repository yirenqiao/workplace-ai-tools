# FlowForge AI manual

## What it is

FlowForge AI takes over chores that come back every day, week or month. You describe the chore in your own words. It tidies files, totals Excel and CSV tables, and prepares notices and email drafts.

Automation is unnerving when things happen before you know what will happen. FlowForge AI **shows you first and runs only what you agreed to.** For 30 days afterwards you can undo it.

It works only inside folders you have chosen. A flow has no way to run commands, send email or reach the internet: there are no such steps.

## Starting

### Windows

1. Right-click `FlowForgeAI-windows.zip` and choose "Extract All".
2. In the new folder, double-click `Start_FlowForgeAI.bat`.
3. Your browser opens and the first setup begins.

> If "Windows protected your PC" appears, choose "More info", then "Run anyway". It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The app checks how fast your PC is. The result stays on the PC.
2. It suggests an AI model that fits. Nothing is downloaded until you press "Download".
3. **You do not need AI.** Choose to start without it, and you can build the same flows from templates and by editing on screen.

## Try it in five minutes

The app comes with the folder of an invented company, Brackenmoor Trading Ltd: sales of three branches, a stock list, overtime, unpaid invoices, contracts, scans. Do with it what you like.

1. On the "Flows" page, open **"Draft an order when stock runs low"**.
2. Press **"Start the rehearsal"**. The flow really runs, on made-up files, and you see the folder before and after. Undo is tried as well. "And on other days" shows what happens when no file has arrived, or when one table has another heading.
3. Press **"Take a look"**. Now the real folder (the sample) is read. Of 8 items, 3 are below their reorder level, so an order email would be drafted. **Nothing has changed yet.**
4. Press **"Run exactly this"**, and once more in the box that opens. The draft appears in the folder "Drafts". A person opens it, checks it and sends it.
5. Press **"Undo this run"**. The folder is back as it was.

![Take a look](img/en/look.png)

## Make a flow from words

![Make from words](img/en/make.png)

1. Open "Make from words" and choose the folder.
2. Describe the chore as you would to a colleague, in English, Japanese or Chinese.
3. Press "Make the flow". On a PC without a GPU this takes between 30 seconds and 3 minutes.

What helps:

- Use the **names of folders and columns** as they are: "in the Sales folder", "add up the Amount for each Branch".
- Say **which files** are meant: "the PDFs", "with final in the name", "everything except the drafts", "older than 90 days", "larger than 10 MB".
- Say **which rows and columns**: "invoices over £1,000", "overtime of 45 or more", "only the columns Name and Overtime".
- Say how new **files** should be called: "save it as Sales total_(today's date).xlsx".
- Say **when**: "every weekday at half past eight", "twice a day at 9 and 4", "on the 1st and 15th of the month at 9", "on the last working day of the month at 5pm".
- Put a fork as "if there are any …; if not …".
- **Keep it short.** For a long request, starting from a template is safer.

The draft is compared with what you wrote.

- Each step carries the words it came from. A step that has no origin in your text is marked **"Not in your words"**. Delete it if you do not want it.
- A part of your request that the flow does not show, such as a figure, a file name or a second time, is listed as **"Perhaps missing from the flow"**. The list is not complete.
- Wishes this app cannot fulfil, such as sending, printing, or "every other Friday", are named.
- If you gave a day but no hour, it says so. Then choose the time under "When".

> The AI is often wrong. Of 60 requests in English that it had never seen, 40 became flows that did exactly the right thing: 17 of 20 easy ones, but only 7 of 16 long ones with several conditions. 11 of the 20 wrong ones carried no warning. That is what the rehearsal and the look are for. Always read the list before you agree.

The AI gets your text, the names of folders and some files, and the headings of tables. It never gets the contents of files.

## Change a flow

![A flow](img/en/flow.png)

- Press a box in the picture to see its settings. Changes are saved at once.
- "Add a step after this one" adds a step, "Delete" removes it.
- A step with a red frame needs fixing. Press the line above the picture to go there.
- The buttons below a name ("Today" and others) put in words that change with the date of the run.
- After a change the flow has to be rehearsed again.

### These fifteen kinds of steps, and no others

| Step | What it does |
|---|---|
| Choose files | By folder, name, age and size. `*.pdf; !*draft*` means all PDFs except those with "draft" in the name. Files not chosen here are never touched |
| Move, Copy, Rename | Into a folder per month, with a number, and so on |
| Pack into a zip, Clear away | What was cleared away can be brought back |
| Read tables | Joins Excel and CSV files by heading. Lines with totals are left out |
| Keep some rows, Drop repeats, Sort | Columns can be compared: "In stock less than [Reorder level]". Several values: "Department is IT; HR" |
| Total up | Total (with the number of rows beside it, if you like), number of rows, average, largest, smallest. The program does the sums |
| Save the table | Excel or CSV, all columns or only some, with a line for the total if you like, also as one file per branch |
| Check and branch | Goes one way or the other, such as "if there is at least one" |
| Leave a notice | Shown in the app, and saved as a text file if you like |
| Draft an email | A person opens, checks and sends it. The app never sends |

## Three stages

1. **Rehearse**: the flow really runs on files made up to suit it. Only the headings of your tables are copied. Your files are not touched.
2. **Take a look**: your folder is read, and you get a list of what would change.
3. **Agree and run**: everything is worked out once more right before. If the folder has changed since you looked, nothing runs and you see the new list.

If one step fails on the way, everything that was done is put back. After a power cut, that happens at the next start.

## When something goes wrong

![Mending a flow](img/en/mend.png)

You see where it stopped, why, and what to do. If the program can mend it, there is a button. It changes the flow, rehearses again and takes a new look.

| Message | What to do |
|---|---|
| There is no column "…" | Press the button to use the closest name, or check the headings |
| … is not a number | Open the file and line shown, or go on without that value |
| The headings differ | Make them alike, or go on with blanks |
| … is open in Excel | Close Excel and look again |
| Formulas that were never calculated | Open the file in Excel and save it once |
| The folder has changed since you looked | Read the new list and decide again |

## At a set time

Under "When", choose every day, weekdays, days of the week, one or more days of the month, its last day or its last working day, and a time. "+ another time" adds a second one on the same day (with the same minutes, such as 9:30 and 16:30). Then tick "Look at the set time".

At that time the app **only looks**, and waits for you on the "Flows" page. No file changes until you agree. Times missed while the app was closed lead to one look at the next start.

## Use your own folders

1. Open "Folders" and press "Browse".
2. Whole drives, Windows and program folders, and your home folder itself cannot be chosen. Pick a folder inside.
3. Try it on a copy of your folder first.

When you no longer need the sample, press "Remove the sample" in "Settings".

## Undo

Open the run on the "Runs" page and press "Undo this run".

- Moved files go back, replaced files get their old contents, new files are taken away.
- Files that somebody has changed since stay as they are, and you are told which.
- Copies are kept for 30 days. After that a run cannot be undone.

## Troubleshooting

| Problem | What to do |
|---|---|
| No page opens | Open http://127.0.0.1:8774/ in your browser |
| The draft takes long | Choose a lighter model under "Models". Templates are instant |
| The draft is not what you meant | Use shorter sentences, or adjust the closest template |
| You want to use a network folder | It works in principle, but only folders on the PC itself were tested. Try a copy first |

## What it cannot do

- Send email or chat messages, print, operate other programs or web pages, run commands.
- Read the contents of PDFs or pictures, old Excel files (.xls), or files with a password.
- Run without your agreement. That is left out on purpose.
- Match two tables by a code, or run every other week, on the first Monday of the month, once a quarter or whenever a file arrives. "Working day" means Monday to Friday: bank holidays are not known.
- Change more than 2,000 files in one run, or work in a folder with more than 5,000.
- Keep the colours, borders, charts or macros of an Excel file. Only the values go into a new table.

## Where the data is

`%LOCALAPPDATA%\GenbaAI` holds flows, records and copies. To uninstall, delete that folder and the extracted one.
