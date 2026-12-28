# AnswerLantern

**Finds the answers to a customer's security questionnaire in the company's own documents, and shows the sentence. A person decides.** A customer sends an Excel, Word or CSV file with a hundred questions: "Is multi-factor authentication used for all cloud services?" "When was a backup last restored?" AnswerLantern finds the questions and the answer cells, searches the policies, lists and records that the company already has, and shows the sentence with its document and section. After a person has decided, only the answer cells of the customer's file are filled in.

![One question: multi-factor authentication is on for only three of four cloud services](docs/img/en/question.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#answerlantern"><img src="docs/intro.en.png" width="440" alt="Video: AnswerLantern in 51 seconds"></a>

Video: [AnswerLantern in 51 seconds](https://yirenqiao.github.io/workplace-ai-tools/#answerlantern), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> **Why it never proposes a "yes"**: on companies it had not seen, the right document was on the screen for 9 of 10 questions (with AI). But where it took the answer for fully shown, that was wrong in 4 of 10 cases, and a wrong "yes" in such a questionnaire can become a breach of contract. So it shows the place, and a person reads and decides. It gives no certificate, and it does not say that a company is secure.

## What it does

1. **Finds the questions.** It reads `.xlsx`, `.docx` and `.csv` files, finds the columns for questions, answers and comments, and the customer's own choices ("Yes / Partially / No"). If it is wrong, a person corrects the columns.
2. **Looks for evidence.** It reads Word, Excel, PDF, CSV and text files, also mails, chats and notes. It asks four things separately: Is there a rule? Was it really done? Was it done recently? Does it hold for everybody? So it can say "there is a rule but no record", "last done 431 days ago" or "only 14 of 15 computers".
3. **Says what has to be read.** Three states stand at the top. *Passage found*: a rule for the topic and a word search that knows no topic lead to the same document; with AI, the model reads the closest passages as well, and its "yes" counts only where the rules have no objection. Beside it stand the closest passages from three other documents, because the exception is mostly written there. *Needs a look*: a part is missing, old, or was found in one way only. *Nothing recognised*: the closest passages are shown all the same. Nothing is green, and nothing is proposed as a "yes", before a person has decided.
4. **Remembers earlier answers.** When another customer asks the same, the earlier answer is offered again. If the document behind it has changed or the record has become too old, the app says so, and it has to be confirmed again.
5. **Takes a last look before sending.** It finds what a careful customer would notice: an answer that names version 2.0 of a policy that is now 3.0, two different answers to the same question, "yes" for supported systems with a Windows 10 computer in the list, a rule of 12 characters and a computer set to 8.
6. **Fills in the customer's file.** Only the cells for answers and comments change. All other cells, formats, formulas and drop-down lists stay as they came. A test compares them.
7. **Has a self-check of its own.** 59 short questions that nearly every customer asks in some form, in the order of the six functions of the NIST Cybersecurity Framework 2.0. It shows the gaps before a customer does, with a plan, dates, people and 48 drafts for missing rules.
8. **Reads the settings of PCs** (Windows) with a script that changes nothing, and takes in results of the other apps of this series on the same PC (rules in force from ShiruBase, passwords in macros from MacroRescue).

![A passage was found: the sentence, and passages from other documents that may name an exception](docs/img/en/found.png)

## Running it

Windows: extract the zip file and double-click `Start_AnswerLantern.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/07-answerlantern
python -m answerlantern
```

The browser opens `http://127.0.0.1:8771/`. 24 documents of a made-up company, one open questionnaire and one that was answered earlier are included, so you can try it at once.

## Measured results

Measured on 28 December 2026. The model ran on GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU) with Qwen3.5 4B, and EmbeddingGemma for the search by meaning.

**The material.** Generative AI that had not seen the program wrote six made-up companies with two questionnaires each (140 documents, 467 questions: policies, chats, lists, mails, notes, in the wording of customers from several countries). For each question it noted what the documents show ("full", "partly", "no", "none"), and in which file. Set A (2 companies) was used for tuning. Set B was opened once, after the rules had been declared final. It went badly, so the program was rebuilt, with A and B for tuning. Set C (2 companies by a new writer, 155 questions) was opened once after that, and nothing in the rules or the prompts was changed afterwards, only what the screens say about the results.

**The one run on set C:**

| 155 questions | without AI | with AI |
|---|---|---|
| Question and answer cells found | 155 of 155 | – |
| Same status as noted with the material (full, partly, no, none) | 74 (48%) | 95 (61%) |
| Same answer to "is it fully shown, or not?" | 103 (66%) | 110 (71%) |
| "Passage found", but the documents do not show the whole answer | 8 of 16 | 13 of 33 |
| "Nothing recognised", but the documents say something | 36 of 60 | 5 of 26 |
| The right document stands on the screen, among the evidence or the closest passages (130 questions with evidence) | 109 (84%) | 118 (91%) |

- **A passage that was found is often not the whole answer**: in half of the cases without AI, in four of ten with AI. In 11 of the 13 cases with AI, the right answer was "partly": the sentence shown was real, but mostly another document told of an exception ("one leaver was forgotten for three weeks"). For this reason the closest passages from three other documents stand beside it. Looked up afterwards on the same set, the evidence and these passages together held all the documents noted for the answer in 3 of 7 such cases without AI and in 7 of 12 with AI (in one more case each, no document was noted). So they help, and they do not replace knowing one's own company.
- What works well is finding the place: for nine of ten questions the right document is on the screen, with the sentence.
- The model took 35 seconds for a question on average. 23 sentences that it "quoted" stood in no document and were dropped.
- Suggestions of the AI for the wording of an answer were tried as well: 10 of 21, compared one by one with the noted answers with the help of generative AI, had a mistake, so this was taken out.
- One of the four runs with the model broke off after 20 questions because of a fault in the measuring script. The other 20 questions were run afterwards with the same rules and prompts.

**The first run on set B**, before the rebuilding (154 questions, without AI): same status 54 (35%), 13 of 24 answers taken for fully shown were not, right document named for 50 of 125 (40%). On set A, which the rules had been tuned with, it had been 114 of 158 (72%) and 3 of 42. The rules had learnt the wording of set A. What changed after that: every question is searched for without needing a topic, a question that somebody asks in a document is no evidence, "passage found" needs two signs, and with AI the model reads every question.

**The present program on the sets it was tuned with** (no independent figures; the model read A and B shortly before the last change to the search):

| | A without AI | A with AI | B without AI | B with AI |
|---|---|---|---|---|
| Same status | 103 of 158 (65%) | 114 of 158 (72%) | 61 of 154 (40%) | 97 of 154 (63%) |
| "Passage found", but not the whole answer | 1 of 28 | 2 of 38 | 1 of 10 | 5 of 30 |

**The customer's files.** All 467 questions of the 12 questionnaires (6 Excel, 3 Word, 3 CSV files) were found with the right answer cells. After filling in every answer cell, nothing else in the files was different.

**What to keep in mind**

- The companies are made up, and the same writer wrote the documents and the questions of a company, so the wording may be closer than in real life. What is "partly" and what is "full" was decided once, by the writer; borderline cases could be seen one step differently. For set C, about ten questions were changed after the work on the answers had begun.
- Not measured: documents of real companies, documents and questionnaires that are not in English, larger models, and how much time the program saves.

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
two signs agree: passage found / one sign: needs a look / nothing recognised
  │
  ├─ draft with its sentence, file and section  ├─ earlier answers, checked again
  ├─ last look before sending                   ├─ plan, drafts for missing rules (Word)
  │
a person decides ─ only the answer cells of the customer's file are filled in

AI (if switched on): reads the closest passages for every question and says how far
    they answer it. Sentences that stand in no document are dropped.
```

- **Why the AI does not decide alone**: a small model says "yes" too easily, and rules do not understand unusual words. So the "yes" of the model counts only where the rules have no objection, and a person confirms it. What the model read before a document changed does not count any more.
- **When in doubt, "partly"**: a wrong "yes" in a questionnaire can become a breach of contract. So the rules lean towards "needs a look".
- **Different kinds of sentences are kept apart**: "must" (a rule), "was done" (a record), "should" and "is planned" (not decided). A draft of a policy does not count.
- **The AI writes nothing that goes to a customer**: a draft consists of sentences and figures copied from the documents. A sentence that the model quotes is compared with the document word for word and dropped if it is not there. The only text it writes is a short note for the management, made from counted figures; numbers in it that are not among them are pointed out.
- **Confidentiality**: such documents show the weak points of a company. With the first settings nothing leaves the PC. Other software gets only numbers and topics over MCP, never the text of a document or the name of a customer.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/07-answerlantern/tests
python apps/07-answerlantern/scripts/quality.py apps/07-answerlantern/tests/companies/c1 apps/07-answerlantern/tests/companies/c2
```

The tests check among other things:

- that only the answer cells of a file are changed: every other cell, format, formula and part of the file is compared
- that a company without documents gets no "yes" for any of 467 questions
- the difference between rules, records, wishes and drafts, and the counting of days
- that the results for the six test companies do not get worse than before, and that every sentence shown stands in a document
- that an earlier answer is marked when the document behind it changes
- that a passage that was found is never proposed as a "yes", and that passages from other documents stand beside it
- that sentences invented by the AI are dropped, and that numbers it invents in the note for the management are pointed out
- that confidential documents are not sent outside, and that what is shown before sending is what is sent
- that no answer is lost when several are written at the same time, or while somebody is typing
- that the texts in English, Japanese and Chinese are complete
- every operation on the screen, on a PC and on a phone

The PC check is also run on a real Windows (GitHub Actions). `scripts/make_samples.py` makes the sample files again.

## What it cannot do

- It cannot know whether people really do what is written. It only sees the documents you add and the results of the PC check.
- It misses and misreads things, and it often does not notice that a second document contradicts the first. The numbers above show how often. Read the sentence and the closest passages before you confirm.
- Its rules read English. The screen is also in Japanese and Chinese, but documents and questionnaires in other languages are not understood without the AI, and that was not measured.
- It does not open questionnaires in online portals, in PDF files or in the old formats `.doc` and `.xls`, and it does not see pictures or scans.
- Questions about finance, quality or the environment are only searched for, not judged.
- It knows the end of support only for Windows, Windows Server and Office (checked on 24 December 2026).
- The hours in the plan and the savings are assumptions.
- It is meant for one person on one computer. There is no login and there are no permissions for different users.
- It has not yet been tried with documents of a real company, and no security expert has reviewed it.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux.

## Sources and licence

- The 45 outcomes shown under "Where this comes from" are quoted unchanged from: National Institute of Standards and Technology (2024) *The NIST Cybersecurity Framework (CSF) 2.0.* NIST CSWP 29. https://doi.org/10.6028/NIST.CSWP.29. Republished courtesy of the National Institute of Standards and Technology. The Japanese and Chinese names of the functions, the questions and all explanations are not NIST's.
- For the questions of the self-check, the UK National Cyber Security Centre's [*Cyber Essentials: Requirements for IT Infrastructure* v3.3](https://www.ncsc.gov.uk/sites/default/files/2026-11/Cyber-Essentials-Requirements-for-IT-Infrastructure-v3-3.pdf) (April 2026) was consulted, not quoted; UK Crown Copyright. All questions and explanations were written for this app.
- AnswerLantern has nothing to do with NIST or the NCSC, is not endorsed by them, and passing its self-check is no certification of any kind.
- All companies, people and customers in the samples and tests are made up.
- Code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
