# HoshiCheck manual

## What it is

A program for companies whose customers ask them to get the security “star”. It helps with the ★3 self-assessment.

★3 is one level of Japan's security evaluation scheme for supply chains (SCS). It has 26 requirements and 107 checks. To be registered, a company must meet all of them and have an SCS security expert confirm it. Applications are planned to open in March 2027 (checked on IPA's site on December 24, 2026).

HoshiCheck is not a list of yes/no questions. It reads the rules, lists and records that a company already has, and does five things:

1. For each of the 107 checks it looks for evidence in the papers and shows what is missing.
2. It looks for contradictions between answers and papers, from the four points of view that the expert uses.
3. It turns the gaps into a plan with an order.
4. It offers draft clauses for missing rules.
5. It writes decisions and answers into IPA's official sheet.

**People decide whether a check is met.** The program misses things and misreads things. It is not an official program of IPA or METI, and it does not guarantee a star.

## Starting

### Windows

1. Right-click `HoshiCheck-windows.zip` and choose “Extract All”.
2. Double-click `Start_HoshiCheck.bat` in the extracted folder.
3. The browser opens and the first setup begins.

> If you see “Windows protected your PC”, choose “More info” and then “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The program checks how fast the PC is. Nothing is sent outside.
2. It suggests a model (the AI itself) that fits the PC. Nothing is downloaded until you press the download button. Models that LocalMind or the other programs downloaded are used as they are.
3. If you do not want a model, press “Start without AI”. Finding evidence, reviewing, planning and exporting all work without it.

## Try it in five minutes

The program comes with 19 papers of a made-up company, みなと台精工.

1. Open “Checks”. You see for how many of the 107 checks evidence was found, is incomplete, or was not found.
2. Press “Incomplete or missing”, open 守秘義務のルール and choose the first one. It says that officers, temporary staff and seconded staff are not covered, because the rule only names 従業員 (employees).
3. Write the two lines below in Notepad, save them as `守秘義務の決まり.txt` and add the file under “Evidence”. Open the same check again: now it says “Evidence was found”.
4. Open “Reviewer's look”. It lists what an expert might point out, such as “It says that there are no servers, but the list has 2” or “The rule says 8 characters, but PCs are set to 6”.
5. In “Plan”, change “Hours per week” from 8 to 2. The target day is now missed, and you see how many hours a week it would take.
6. In “Hand it in”, export the official sheet.

The two lines for step 3:

```
第1条（適用範囲）この決まりは、役員、従業員、派遣社員及び受入出向者に適用する。
第2条（秘密）業務で知った秘密を、許可なく他に漏らしてはならない。
```

![One check](img/en/check.png)

## Using it for your own company

1. Press “New assessment” at the top and enter the name of the company.
2. Under “Evidence”, add rules, procedures, contract templates, device lists, records of checks and training, and notices to staff.
3. Under “Hand it in”, fill in the details of the organisation and the questions about the scope.
4. Under “Checks”, read what was found for each one and decide: met, not met or not applicable.
5. Go through “Reviewer's look”.
6. Download the plan as a Word file and close the gaps. Add new rules and records to the evidence as they are made.
7. When everything is there, export the official sheet and give it to the expert.

## The parts

### Evidence

- It reads Word (`.docx`), Excel (`.xlsx`), PDF, CSV, text, Markdown and results of the PC check (`.json`), up to 30 MB each.
- Papers are read clause by clause, row by row, and message by message.
- PDFs that are only pictures (scans) cannot be read. Run text recognition on them first.
- Papers marked 案 (draft) or 改定中 (being revised) do not count as evidence.

### Checks

- **Evidence found**: sentences or tables that fit the condition were found. There can be mistakes, so always read them before you decide.
- **Incomplete**: the papers touch on it but something is missing, for example “there is a rule but no record”, “last done 406 days ago”, or “the list has 14 devices, only 13 are protected”.
- **Nothing found**: it is not in the papers you added. Check whether you forgot one.
- Anything that speaks against a check comes first, with a red line.
- The answer field can be filled with a draft. Dates, names of papers, clause numbers and counts are copied from the papers.
- The official guide says when a check may be marked as not applicable. Where the guide allows no such case, the page says so.

### Checking the settings of PCs

A rule may say “at least 8 characters” while the PCs are set to something else.
“Check this PC” reads the lockout, the password length, the virus protection, autorun and the last update. For other PCs, use the zip file offered on the page.

- It only reads settings. It changes nothing and collects no user names and no file contents.
- If your company manages PC settings centrally, ask the people in charge first.

### Results of the other programs as evidence

Papers that are not confidential can be taken from programs running on the same PC.

| Program | What is taken |
|---|---|
| ShiruBase | clauses of the rules in force |
| MacroRescue | whether a macro contains a password (never the password itself) |
| LocalMind | company papers |
| HelpDesk AI | published procedures |

### Reviewer's look

It goes through the answers from the four points of view of the official guide: complete, exact, in time, consistent.

- empty answers, or answers that only say 検討中 (being considered) or 適宜 (as needed)
- answers without the day, frequency or number that the question asks for
- old versions of a rule, or names of papers that do not exist
- records older than a year, or that will be older than a year on the target day
- numbers in a rule that differ from the settings of the PCs

The points of view are official. What exactly is looked for was decided for this program.

![Reviewer's look](img/en/review.png)

### Plan

- Gaps are grouped into pieces of work such as “fix the rule” or “complete the list”. What depends on a list comes after the list.
- The hours are assumptions (1 to 8 hours per check), added up. Adjust them to your company.
- The draft clauses were written for this program. Fill in the parts in ［ ］ yourself.

![Plan](img/en/plan.png)

### Hand it in

- The official sheet is the Excel file that IPA publishes. Only the cells meant for it are filled in. Signatures and dates stay empty.
- Choose the signed PDF to calculate and record its SHA-256 (a fingerprint of the file). The PDF itself is not stored.
- When IPA publishes a newer sheet, you can load it. The program shows which checks changed.

## AI settings

Choose under “Settings”.

| Choice | What happens |
|---|---|
| In-house only (default) | only the model on this PC is used |
| Split by sensitivity | papers up to the level you allow may go to a commercial API. The text is shown to you before it is sent |
| Do not use AI | finding evidence, reviewing, planning and exporting still work |

The AI does only three things. It does not decide whether a check is met.

- It looks for wording that the rules do not know. Only sentences that stand word for word in a paper are shown. Others are thrown away. Some may have little to do with the check, so read them as candidates.
- It adapts a draft clause to the wording of your rules. New numbers and places it filled in by itself are pointed out.
- It writes a note for the management. Its numbers are compared with the ones the program calculated.

Other programs can read the progress and the list of open checks over MCP (`http://127.0.0.1:8771/mcp`). Texts of papers and the name of the company are not given out.

## Where the data is, and backups

Papers, decisions and answers are in this folder. It is also shown at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI\hoshicheck
```

- Backup: quit HoshiCheck, then copy the folder.
- Removing the sample: use the button in “Settings”. Your own assessments stay.
- The folder describes the weak points of your company. Be careful whom you give it to.

## If something goes wrong

| What you see | What to do |
|---|---|
| The browser does not open | open `http://127.0.0.1:8771/` |
| Port 8771 is used by another program | start with another number: `Start_HoshiCheck.bat --port 9771` |
| A rule exists but nothing was found | your company may word it in its own way. Let the AI read it again, or read the paper and decide yourself |
| An unrelated sentence is shown as evidence | you decide. Open the paper and write the right sentence into the answer |
| “Within a year” looks wrong | check the day of the assessment in its settings |
| The PC check gives no result | your company may block PowerShell. Ask the people in charge |

## What it cannot do

- It cannot decide whether you comply, guarantee a star, or replace the expert.
- It misses and misreads things. With papers of companies it had never seen, two thirds of the checks shown as “evidence found” were right (the README explains how this was measured).
- It only sees the papers you add and the results of the PC check. It cannot know whether people really do what is written.
- It does not cover ★4.
- It cannot read PDFs that are only pictures, old Word and Excel files (`.doc`, `.xls`) or photos.
- It knows the end of support only for Windows, Windows Server and Office, as of December 24, 2026.
- The criteria can change. Check IPA's site for the latest documents before you apply.
- The PC check and the double-click version have not yet been tried on a Windows PC of the author.

Source of the criteria: Information-technology Promotion Agency, Japan (IPA), 「SCS-410 ★3・★4 自己評価等ガイド 別紙 アセスメントシート」 v1.0.1
