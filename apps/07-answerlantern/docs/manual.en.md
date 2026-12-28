# AnswerLantern manual

## What it is

A program for the person in the company who gets the security questionnaires of customers.

AnswerLantern reads the policies, lists and records that you already have, and does five things:

1. It finds the questions and the answer cells in the customer's file.
2. For each question it searches your documents and shows the sentence, word for word, with its place, and what is missing.
3. It offers the answers you gave to other customers, and tells you when they are out of date.
4. It takes a last look before you send the file back.
5. It fills in the answers that you decided on, and changes nothing else in the file.

There is also a self-check with 59 questions, so that you find the gaps before a customer does.

**People decide what is answered.** The program finds the right document for about nine of ten questions (with AI), but it often misses that another document names an exception. So it never proposes a “yes”. It gives no certificate, and it does not say that your company is secure.

## Starting

### Windows

1. Right-click `AnswerLantern-windows.zip` and choose “Extract All”.
2. Double-click `Start_AnswerLantern.bat` in the extracted folder.
3. The browser opens and the first setup begins.

> If you see “Windows protected your PC”, choose “More info” and then “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The program checks how fast the PC is. Nothing is sent outside.
2. It suggests a model (the AI itself) that fits the PC. Nothing is downloaded until you press the download button. Models that LocalMind or the other programs downloaded are used as they are.
3. If you do not want a model, press “Start without AI”. Everything except two kinds of buttons works without it: “Let the AI read again” and the note for the management.

## Try it in five minutes

The program comes with 24 documents of a made-up company, Brackenmoor Trading Ltd, and a questionnaire of its made-up customer Fennick & Pask.

1. Open “Questionnaires” and choose “Fennick & Pask”. The three numbers at the top show for how many questions a passage was found, how many need a look, and for how many nothing was recognised.
2. Choose question 3.2, “What is the minimum length of passwords?”. The policy says 12 characters, but one laptop is set to 8. Below you see what another customer was told in June, and that this is out of date.
3. Choose question 4.6 about the website. Nothing was recognised. Write the four lines below in Notepad, save them as `Website monitoring.txt` and add the file under “Our documents”. Open the question again: now there is a draft with its source.
4. Open “Final look”. It says, among other things, that an answer names version 2.0 of a policy that is now 3.0.
5. In “Plan”, change “Hours per week” from 6 to 1. The date is now missed, and you see how many hours a week it would take.
6. In “Send back”, download the filled-in file and compare it with the original.

The four lines for step 3:

```
Website monitoring
Version: 1.0
Effective from: 1 June 2026
1.1 Our website is monitored for changes around the clock by Fenwater IT Services.
```

![The questions of a customer](img/en/questions.png)

## Using it for your own company

1. Press “New company” at the top and enter the name.
2. Under “Our documents”, add policies, procedures, device lists, exports of your virus protection, records of updates, backups and training, contracts, notes and mails to all staff. Add them just as they are.
3. Go through the self-check once. Its questions come back in most questionnaires.
4. When a customer sends a file, press “Open a questionnaire”.
5. Go through the questions one by one. Read the passage and the ones from other documents, then decide.
6. Go through “Final look”, then download the file under “Send back” and press “Mark as sent”.

## The parts

### Questionnaires

- It reads Excel (`.xlsx`), Word (`.docx`) and CSV files. The questions must stand in a table.
- If a question is missing or an answer would go into the wrong cell, press “Wrong questions or answer cells?”, correct the columns and rows, and read the file again. Answers that you have confirmed stay.
- “Customer and date” sets the day by which the file has to be back. The plan and the final look use it.

### Questions

| Mark | What it means |
|---|---|
| passage found | Two signs lead to the same document. Read it, then decide: another document may name an exception. |
| needs a look | Something was found, but in one way only, or a part is missing, old, or not true for everybody. The reason stands below the question. |
| documents say no | A document says that it is not done. |
| nothing recognised | No sentence was recognised as an answer, so there is no draft. The closest passages are shown all the same. |
| answered before | Another customer asked the same. |
| earlier answer out of date | The document behind it has changed, is gone, or its record is too old. |

The marks are blue, yellow or grey as long as nobody has decided. Green stands only for answers that a person has confirmed. In the test with unknown companies, four of ten “passage found” were not the whole answer with AI, and half of them without AI, mostly because another document named an exception.

### One question

![One question](img/en/question.png)

- On the left is what the documents say. What speaks against a “yes” comes first, with a red line. Below, under “Read these too: they may name an exception”, stand the closest passages from three other documents. Press the name of a document to read it.

![A passage was found](img/en/found.png)

- On the right is your answer. The draft is copied from the sentences on the left. Change it as you like.
- “Confirm as” decides. Nothing is chosen before you press it. If the customer's file has a list of choices, the fitting one is chosen. If none fits, you choose.
- “Who” and “Until” go into the plan, “Notes for yourselves” into the overview. They never go to the customer.
- “Draft for what is missing” is a rule that would close the gap. Fill in the parts in [ ], and add it to your documents once it is true.

### Our documents

- It reads Word (`.docx`), Excel (`.xlsx`), PDF, CSV, text, Markdown and results of the PC check (`.json`), up to 30 MB each.
- PDFs that are only pictures (scans) cannot be read. Run text recognition on them first.
- Documents that are marked as a draft do not count as evidence.
- “Level” shows whether a document is internal or confidential. Press it to change it. Confidential documents are never sent to a commercial API.

### Checking the settings of PCs

A policy may say “at least 12 characters” while a PC is set to something else. “Check this PC” reads the firewall, password length and lockout, the guest account, AutoRun, updates, administrator rights, encryption and malware protection. For other PCs, use the zip file offered on the page.

- It only reads settings. It changes nothing and collects no user names and no file contents.
- If your company manages PC settings centrally, ask the people in charge first.

### Results of the other programs as evidence

Documents that are not confidential can be taken from programs running on the same PC.

| Program | What is taken |
|---|---|
| ShiruBase | clauses of the rules in force |
| MacroRescue | whether a macro contains a password (never the password itself) |
| LocalMind | company documents |
| HelpDesk AI | published procedures |

### Final look

It goes through your answers from four points of view: complete, exact, in time, consistent.

- open questions, empty answers, and answers such as “as agreed”
- a “yes” although the documents show less
- old versions of a policy, or names of documents that do not exist
- records that will be too old on the day the file is due, and systems whose support ends before then
- two different answers to the same question, also compared with what another customer was told
- numbers in a rule that differ from the settings of the PCs

![Final look](img/en/review.png)

### Plan

- What is missing is grouped into pieces of work, such as “Install updates in time”. What depends on a list comes after the list.
- The hours are assumptions (1 to 4 hours per topic), added up. Adjust them to your company.
- The plan and the drafts for missing rules can be downloaded for Word.

![Plan](img/en/plan.png)

### Send back

- The filled-in file is the customer's own file. Only the cells for answers and comments change. Questions that are still open stay empty.
- You can switch off the sources in the comments.
- The overview (Excel) is for yourselves: every question, the sentences behind it, who does what, and the documents with their SHA-256 (a fingerprint of the file).

### Self-check

59 questions in the order of the six functions of the NIST Cybersecurity Framework 2.0: Govern, Identify, Protect, Detect, Respond, Recover. Under “Where this comes from” you see the outcomes of the framework that belong to a question. The questions were written for this program. Passing them is no certification.

## AI settings

Choose under “Settings”.

| Choice | What happens |
|---|---|
| In-house only (default) | only the model on this PC is used |
| Split by sensitivity | documents up to the level you allow may go to a commercial API. The text is shown to you before it is sent |
| Do not use AI | everything except the buttons for the AI still works |

The AI never decides how a question is answered. It does two things only.

- “Let the AI read again” reads the closest passages for a question, or for all open questions in the background (about 40 seconds each on a PC without a graphics card). It says how far they answer the question. Only sentences that stand word for word in a document are shown. A “yes” of the AI counts only where the rules have no objection. When you add or remove a document, the AI has to read again.
- “Let the AI write a note for the management” makes a few sentences from the counted figures of the plan. Numbers that are not among them are pointed out.

The AI writes nothing that goes to a customer.

Other programs can read the progress and the list of open questions over MCP (`http://127.0.0.1:8771/mcp`). Texts of documents and names of companies are not given out.

## Where the data is, and backups

Documents, questionnaires and answers are in this folder. It is also shown at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI\answerlantern
```

- Backup: quit AnswerLantern, then copy the folder.
- Removing the sample: use the button in “Settings”. Your own companies stay.
- The folder describes the weak points of your company. Be careful whom you give it to.

## If something goes wrong

| What you see | What to do |
|---|---|
| The browser does not open | open `http://127.0.0.1:8771/` |
| Port 8771 is used by another program | start with another number: `Start_AnswerLantern.bat --port 9771` |
| Questions are missing | press “Wrong questions or answer cells?” and choose the columns |
| A document says it, but nothing was found | your company may word it in its own way. Let the AI read it again, or read the document and answer yourself |
| An unrelated sentence is shown | do not confirm it. Write the right sentence into the answer |
| “Too old” looks wrong | check the day of the check under “Edit company” |
| The PC check gives no result | your company may block PowerShell. Ask the people in charge |

## What it cannot do

- It cannot know whether people really do what is written.
- It misses and misreads things. The README shows how often, and how this was measured.
- Documents and questionnaires are read in English.
- It does not fill in online portals, PDF forms or old files (`.doc`, `.xls`), and it does not see pictures.
- It knows the end of support only for Windows, Windows Server and Office, as of 24 December 2026.
- The PC check has only run on Windows in automatic tests, and the double-click version is started there once before each release. Its screens were only operated with Wine on Linux.

## Sources

The 45 outcomes shown under “Where this comes from” are quoted unchanged from: National Institute of Standards and Technology (2024) The NIST Cybersecurity Framework (CSF) 2.0. NIST CSWP 29. https://doi.org/10.6028/NIST.CSWP.29. Republished courtesy of the National Institute of Standards and Technology.

Consulted, not quoted: National Cyber Security Centre, Cyber Essentials: Requirements for IT Infrastructure v3.3 (UK Crown Copyright). The questions and explanations were written for this program. AnswerLantern has nothing to do with NIST or the NCSC.
