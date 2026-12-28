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

The figures for this version are being measured. They will stand here with the way they were measured.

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
python apps/07-hoshicheck/scripts/quality.py apps/07-hoshicheck/tests/companies/b1 apps/07-hoshicheck/tests/companies/b2
```

The tests check among other things:

- that only the answer cells of a file are changed: every other cell, format, formula and part of the file is compared
- that a company without papers gets no "yes" for any of 158 questions
- the difference between rules, records, wishes and drafts, and the counting of days
- that the results for the four test companies do not get worse than before, and that every sentence shown stands in a paper
- that an earlier answer is marked when the paper behind it changes
- that sentences and numbers invented by the AI are dropped or pointed out
- that confidential papers are not sent outside
- that no answer is lost when several are written at the same time, or while somebody is typing
- that the texts in English, Japanese and Chinese are complete
- every operation on the screen, on a PC and on a phone

The PC check is also run on a real Windows (GitHub Actions). `scripts/make_samples.py` makes the sample files again.

## What it cannot do

- It cannot know whether people really do what is written. It only sees the papers you add and the results of the PC check.
- It misses and misreads things. The numbers above show how often. Read the sentence before you confirm.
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
