# HoshiCheck

**Answers the security questionnaires of customers from the company's own papers.** A customer sends an Excel, Word or CSV file with a hundred questions: "Is multi-factor authentication used for all cloud services?" "When was a backup last restored?" HoshiCheck finds the questions and the answer cells, looks for the answers in the policies, lists and records that the company already has, and shows the sentence behind each draft. A person confirms. Then only the answer cells of the customer's file are filled in.

日本語: [README.ja.md](README.ja.md)

![One question: multi-factor authentication is on for only three of four cloud services](docs/img/en/question.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> HoshiCheck shows what the papers say. It gives no certificate, and it does not say that a company is secure. Without evidence there is no "yes".

## What it does

1. **Finds the questions.** It reads `.xlsx`, `.docx` and `.csv` files, finds the columns for questions, answers and comments, and the customer's own choices ("Yes / Partially / No"). If it is wrong, a person corrects the columns.
2. **Looks for evidence.** It reads Word, Excel, PDF, CSV and text files, also mails, chats and notes. It asks four things separately: Is there a rule? Was it really done? Was it done recently? Does it hold for everybody? So it can say "there is a rule but no record", "last done 431 days ago" or "only 14 of 15 computers".
3. **Marks honestly.** "Evidence found" needs two signs: a rule for the topic and a word search that knows no topic, which lead to the same paper. With AI, the model reads the closest passages as well; its "yes" counts only where the rules have no objection. Everything else is "needs a look", with the closest passages beside it, so that nobody has to look for the paper. Three numbers stand at the top: how many answers are ready to confirm, how many need a look, and for how many there is no evidence. Drafts that are not confirmed never get into the file.
4. **Remembers earlier answers.** When another customer asks the same, the earlier answer is offered again. If the paper behind it has changed or the record has become too old, the app says so, and it has to be confirmed again.
5. **Takes a last look before sending.** It finds what a careful customer would notice: an answer that names version 2.0 of a policy that is now 3.0, two different answers to the same question, "yes" for supported systems with a Windows 10 computer in the list, a rule of 12 characters and a computer set to 8.
6. **Fills in the customer's file.** Only the cells for answers and comments change. All other cells, formats, formulas and drop-down lists stay as they came. A test compares them.
7. **Has a self-check of its own.** 59 short questions that nearly every customer asks in some form, in the order of the six functions of the NIST Cybersecurity Framework 2.0. It shows the gaps before a customer does, with a plan, dates, people and 48 drafts for missing rules.
8. **Reads the settings of PCs** (Windows) with a script that changes nothing, and takes in results of the other apps of this series on the same PC (rules in force from ShiruBase, passwords in macros from MacroRescue).

![The questions of a customer with the three numbers at the top](docs/img/en/questions.png)

## Running it

Windows: extract the zip file and double-click `Start_HoshiCheck.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/07-hoshicheck
python -m hoshicheck
```

The browser opens `http://127.0.0.1:8771/`. 24 papers of a made-up company, one open questionnaire and one that was answered earlier are included, so you can try it at once.

## Measured results

Measured on 28 December 2026. The model ran on GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU) with Qwen3.5 4B, and EmbeddingGemma for the search by meaning.

**The material.** Generative AI that had not seen the program wrote six made-up companies with two questionnaires each (140 papers, 467 questions: policies, chats, lists, mails, notes, in the wording of customers from several countries). For each question it noted what the papers show ("full", "partly", "no", "none"), and in which file. Set A (2 companies) was used for tuning. Set B was opened once, after the rules had been declared final. It went badly, so the program was rebuilt, with A and B for tuning. Set C (2 companies by a new writer, 155 questions) was opened once after that, and nothing in the rules or the prompts was changed afterwards.

**The one run on set C:**

| 155 questions | without AI | with AI |
|---|---|---|
| Question and answer cells found | 155 of 155 | – |
| Same status as noted with the material (full, partly, no, none) | 74 (48%) | 95 (61%) |
| Same answer to "is it fully shown, or not?" | 103 (66%) | 110 (71%) |
| "Evidence found" that was wrong | 8 of 16 | 13 of 33 |
| The right paper stands on the screen, among the evidence or the closest passages (130 questions with evidence) | 109 (84%) | 118 (91%) |

- **"Evidence found" is still wrong too often**: in half of the cases without AI, in four of ten with AI. In 11 of the 13 wrong cases with AI, the right answer was "partly": the sentence shown was real, but mostly another paper told of an exception ("one leaver was forgotten for three weeks"). So read the closest passages as well before you say yes. The app never answers by itself.
- What works well is finding the place: for nine of ten questions the right paper is on the screen, with the sentence.
- The model took 35 seconds for a question on average. 23 sentences that it "quoted" stood in no paper and were dropped.
- **The wording that the AI suggests is weak.** For one of the four questionnaires, the 21 suggestions were compared one by one with the noted answers, with the help of generative AI: 10 contained a mistake. The screen says so beside every suggestion. The marks for numbers and for words such as "all" that stand in no source were on 3 of these 10, so they do not replace the comparison.
- One of the four runs with the model broke off after 20 questions because of a fault in the measuring script. The other 20 questions were run afterwards with the same rules and prompts.

**The first run on set B**, before the rebuilding (154 questions, without AI): same status 54 (35%), 13 of 24 "evidence found" wrong, right paper named for 50 of 125 (40%). On set A, which the rules had been tuned with, it had been 114 of 158 (72%) and 3 of 42 wrong. The rules had learnt the wording of set A. What changed after that: every question is searched for without needing a topic, a question that somebody asks in a paper is no evidence, "evidence found" needs two signs, and with AI the model reads every question.

**The present program on the sets it was tuned with** (no independent figures; the model read A and B shortly before the last change to the search):

| | A without AI | A with AI | B without AI | B with AI |
|---|---|---|---|---|
| Same status | 103 of 158 (65%) | 114 of 158 (72%) | 61 of 154 (40%) | 97 of 154 (63%) |
| "Evidence found" that was wrong | 1 of 28 | 2 of 38 | 1 of 10 | 5 of 30 |

**The customer's files.** All 467 questions of the 12 questionnaires (6 Excel, 3 Word, 3 CSV files) were found with the right answer cells. After filling in every answer cell, nothing else in the files was different.

**What to keep in mind**

- The companies are made up, and the same writer wrote the papers and the questions of a company, so the wording may be closer than in real life. What is "partly" and what is "full" was decided once, by the writer; borderline cases could be seen one step differently. For set C, about ten questions were changed after the work on the answers had begun.
- Not measured: papers of real companies, papers and questionnaires that are not in English, larger models, and how much time the program saves.

The measurement can be repeated with `scripts/quality.py`. The companies and the noted answers are in `tests/companies`.

## How it works

```
the customer's file (.xlsx .docx .csv) ─ questions, answer cells, choices ─┐
policies, lists, records, mails ─ split into clauses, rows, messages ──────┤
results of the PC check, other apps (MCP, 127.0.0.1 only) ─────────────────┤
                                                                           │
  ┌────────────────────────────────────────────────────────────────────────┘
for every question: a search by words (and by meaning, with AI) and the rules of its topic
  │
two signs agree: evidence found / one sign: needs a look / nothing: no evidence
  │
  ├─ draft with its sentence, file and section  ├─ earlier answers, checked again
  ├─ last look before sending                   ├─ plan, drafts for missing rules (Word)
  │
a person confirms ─ only the answer cells of the customer's file are filled in

AI (if switched on): reads the closest passages for every question, says how far
    they answer it, and words an answer. Sentences that stand in no paper are dropped.
```

- **Why the AI does not decide alone**: a small model says "yes" too easily, and rules do not understand unusual words. So the "yes" of the model counts only where the rules have no objection, and a person confirms it. What the model read before a paper changed does not count any more.
- **When in doubt, "partly"**: a wrong "yes" in a questionnaire can become a breach of contract. So the rules lean towards "needs a look".
- **Different kinds of sentences are kept apart**: "must" (a rule), "was done" (a record), "should" and "is planned" (not decided). A draft of a policy does not count.
- **Checking what the AI writes**: a quote is compared with the paper word for word and dropped if it is not there. Numbers in a suggested wording that stand in no source are pointed out.
- **Confidentiality**: such papers show the weak points of a company. With the first settings nothing leaves the PC. Other software gets only numbers and topics over MCP, never the text of a paper or the name of a customer.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/07-hoshicheck/tests
python apps/07-hoshicheck/scripts/quality.py apps/07-hoshicheck/tests/companies/c1 apps/07-hoshicheck/tests/companies/c2
```

The tests check among other things:

- that only the answer cells of a file are changed: every other cell, format, formula and part of the file is compared
- that a company without papers gets no "yes" for any of 467 questions
- the difference between rules, records, wishes and drafts, and the counting of days
- that the results for the six test companies do not get worse than before, and that every sentence shown stands in a paper
- that an earlier answer is marked when the paper behind it changes
- that sentences and numbers invented by the AI are dropped or pointed out
- that confidential papers are not sent outside
- that no answer is lost when several are written at the same time, or while somebody is typing
- that the texts in English, Japanese and Chinese are complete
- every operation on the screen, on a PC and on a phone

The PC check is also run on a real Windows (GitHub Actions). `scripts/make_samples.py` makes the sample files again.

## What it cannot do

- It cannot know whether people really do what is written. It only sees the papers you add and the results of the PC check.
- It misses and misreads things, and it often does not notice that a second paper contradicts the first. The numbers above show how often. Read the sentence and the closest passages before you confirm.
- Its rules read English. The screen is also in Japanese and Chinese, but papers and questionnaires in other languages are not understood without the AI, and that was not measured.
- It does not open questionnaires in online portals, in PDF files or in the old formats `.doc` and `.xls`, and it does not see pictures or scans.
- Questions about finance, quality or the environment are only searched for, not judged.
- It knows the end of support only for Windows, Windows Server and Office (checked on 24 December 2026).
- The hours in the plan and the savings are assumptions.
- It is meant for one person on one computer. There is no login and there are no permissions for different users.
- It has not yet been tried with papers of a real company, and no security expert has reviewed it.
- The double-click version has only been checked with Wine on Linux.

## Sources and licence

- The outcomes shown under "Where this comes from" are quoted from: National Institute of Standards and Technology (2024) *The NIST Cybersecurity Framework (CSF) 2.0.* NIST CSWP 29. https://doi.org/10.6028/NIST.CSWP.29. Republished courtesy of the National Institute of Standards and Technology.
- For the questions of the self-check, the UK National Cyber Security Centre's *Cyber Essentials: Requirements for IT Infrastructure* v3.3 (April 2026) was consulted. All questions and explanations were written for this app; nothing is quoted. [Document](https://www.ncsc.gov.uk/sites/default/files/2026-11/Cyber-Essentials-Requirements-for-IT-Infrastructure-v3-3.pdf), [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
- HoshiCheck has nothing to do with NIST or the NCSC, is not endorsed by them, and passing its self-check is no certification of any kind.
- All companies, people and customers in the samples and tests are made up.
- Code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
