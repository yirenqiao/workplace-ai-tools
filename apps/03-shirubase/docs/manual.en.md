# ShiruBase manual

## What it is

Ask about the policies, handbooks and guides of a company in your own words. Every answer names the document and the clause.
Policies are revised. ShiruBase reads the start and end dates and only answers from the version that is valid today. Write “last December” and it uses the version of that time.
Its other job is checking: it finds contradictions (“the policy says 7 days, the guide says 10”), references that lead nowhere, and documents that have expired.
What you can see depends on the department. You are not even told that a closed document exists.

The app reads policies in English and in Japanese. The sample and the measurements in the README are English.

## Starting

### Windows

1. Right-click `ShiruBase-windows.zip` and choose “Extract All”.
2. Double-click `Start_ShiruBase.bat` in the new folder.
3. The browser opens and the first setup begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this software was made by one person and is not signed.

To quit, close the black window.

### First setup (once)

1. The app looks at your computer. The result is not sent anywhere.
2. It suggests a model (the AI itself) that fits. Nothing is downloaded until you press “Download”. Models from LocalMind and the other apps are used as they are.
3. Then also install the small model under “Search by meaning” at the bottom of the first page (0.3 GB). A question about a “cab” then finds the clause about taxis.
4. If you do not want a model, choose “Start without AI”. Clauses are found by their words, and versions, dates and references are still checked.

## Try it in 5 minutes

25 documents of Brackenmoor Trading Ltd, a made-up British wholesaler, are included.

1. Under “Ask a question”, press “I'm going to Edinburgh. How much can the hotel cost?”. Next to the answer and the clause you see that the amount changes next April.
2. Press “What was the hotel limit in Edinburgh last December?”. It answers from version 4, which was valid then.
3. Press “What's on the canteen menu?”. It says that nothing was found.
4. Change “Viewing as” at the top to “Priya Nair (Finance)”, open “Checks” and press “Let the AI compare clauses”. Contradictions appear with both clauses side by side.
5. Open “Travel and Expenses Policy” under “Documents”. You see what changed since the last version and which other documents have to be looked at.
6. Change “Viewing as” to “Karen Whitfield (HR)”. The document about bonuses, which only HR may read, appears in the list. Change to “Aisha Khan (Sales)” and it is gone, together with every finding about it.

![An answer](img/en/answer.png)

## Functions

### Ask a question

- Press the number behind a sentence to go to its clause. Press the name of a document to open the clause in the full text.
- Figures and sentences of the answer are checked against the clauses. A red box tells you when something does not match.
- The date is taken from the question. Enter a date in “As of” to use the versions valid on that day.
- Coming changes, differences between then and now, and contradictions with other documents are found by the program and shown below the answer.
- “This helped” counts towards the savings.

### Documents

- Word, PDF, Excel and text files, up to 30 MB each. Clause numbers that Word counts by itself are read as well.
- The number, version, dates, owner and audience are read from the text (“Effective from: 1 April 2026”, “Audience: Finance and IT only”). Correct them with “Correct what was read”.
- Clauses can be numbered “7.2”, “Section 7 – Accommodation” or “Clause 12”. Headings without a number work as well.
- A document that does not say who may read it is only shown to the department that added it.
- Set a “Shared folder”, and “Read again” only reads files that changed. The files are never modified. A subfolder with the name of a department belongs to that department.
- Only document managers can add and change documents.

### Comparing versions

A document with two or more versions shows the differences clause by clause, and below them the other documents that have to be looked at:

- places that name a changed clause (“as set out in section 9 of the Travel and Expenses Policy”)
- places about the same thing that still have the old amount or period

![What a revision touches](img/en/revision.png)

### Checks

| Kind | What it finds |
|---|---|
| Contradiction | Two clauses about the same thing with a different amount, deadline, person in charge or permission |
| Suspicion | Pairs that the AI called different but that may simply be about two matters: the clauses are less alike, or the program cannot see the difference itself |
| Broken reference | A document that was renamed, a clause that does not exist (also in the document itself, “see clause 12”), or a clause that now says something else |
| Expired, review due | Documents past their end date or review date |

- For contradictions the AI reads pairs of similar clauses and copies two sentences. The program checks that both sentences exist and that they really differ. A sentence that does not exist is not shown, and a difference that the program cannot see is only a suspicion.
- “Normally takes precedence” is a hint from the kind of document (a policy before a guide) and its date. The department in charge decides.
- You can set each finding to “In progress”, “Fixed” or “No problem” and add a note. When a clause changes, it is checked again.
- Questions that the policies did not answer are collected here. They are candidates for new clauses.

![Checks](img/en/checks.png)

### Savings

Only look-ups marked “This helped”, findings marked “Fixed” and revisions marked “I have looked at all of them” are counted. The amount is an estimate. Set the minutes and the hourly wage to fit your company.

## AI settings

Choose under “Settings”.

| Choice | What happens |
|---|---|
| In-house only (initial setting) | Only the models on this PC are used |
| Split by sensitivity | Only public documents may use a commercial API. Company policies are only sent if you widen the limit to “Internal” |
| Do not use AI | Clauses are shown as they are, without written answers or comparison |

Confidential documents, the comparison of clauses and the search by meaning always stay on this PC. Before anything is sent to a commercial API, the exact text is shown.

Other software can look up clauses by MCP (`http://127.0.0.1:8767/mcp`), limited to documents that are open to everybody and not confidential.

## Where data is stored, and backup

Documents, checks, logs and models are in one folder. You can also see it at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI
```

- Backup: quit ShiruBase and copy this folder. You can leave out `models`, which is large.
- Remove the sample: press “Remove the sample” under “Settings”. Your own documents stay.
- Start over: press “Clear everything and start over”. You can try it as often as you like.
- Remove everything: delete this folder and the folder you extracted.

## Troubleshooting

| What you see | What to do |
|---|---|
| The browser does not open | Open `http://127.0.0.1:8767/` |
| Port 8767 is used by another program | Start with another number: `Start_ShiruBase.bat --port 9767` |
| A document you added is not used | Under “Documents”, check that it is “Valid” and open to the department. If the text does not say who may read it, only your department can |
| Wrong start date or version | Correct it with “Correct what was read”. Corrections stay when the file is read again |
| Clauses that have nothing to do with the question | Check under “Settings” that “Search by meaning” is installed |
| The comparison takes long | A pair takes 20 to 35 seconds without a graphics card, 75 pairs about 25 to 45 minutes. The most promising pairs come first, so you can stop early and go on later |
| No text was found | The PDF is only a scan. Add a file that contains text |
| Not enough free memory | Close other programs, or quit LocalMind and the other apps |

## What it cannot do

- It does not find every contradiction: in the final test 6 of 12. It is better at figures; differences in words are often missed. Rules spread over three or more documents are hard for it as well.
- Answers point to clauses. They are not legal advice or the final decision of the company.
- It does not calculate amounts or combine conditions. It shows what is written.
- It cannot read PDFs that are only scans. There is no text recognition.
- Fine conditions in tables and content of figures may be read wrongly.
- There is no login. Choosing a person only shows how departments are separated. In real use it has to be connected to the company's sign-in.
- It does not rewrite policies. It shows what to change.
- It was tested on Linux and on Wine under Linux. On a real Windows, it is started once before each release; longer use there has not been tested.
