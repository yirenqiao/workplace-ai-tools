# ShiruBase

**Answers the question "which company rule is the right one?"** Ask in everyday words, and the answer names the clause in the version that is valid today. It also finds contradictions between regulations, references that lead nowhere, and expired documents.

The interface is in English, Japanese and Chinese. The app reads Japanese company regulations, and the sample documents are Japanese.

日本語: [README.ja.md](README.ja.md)

![An answer with its clauses, a coming change and a contradiction](docs/img/en/answer.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF: [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **Uses the right version**: The program works out from the start and end dates which version is valid on a day. Write "I went on a business trip last December" and it answers from the version of that time. It also tells you what will change in the next business year.
2. **Finds contradictions**: It shows two clauses side by side, for example "the regulation says within 7 days, the manual says within 10 days". It gives a hint which one normally goes first, based on the kind of document and the date.
3. **Finds broken references**: It looks for references to a clause that is gone, to a regulation that was renamed, and to a clause that says something else since a revision. This does not use AI.
4. **Shows what a revision touches**: It lists the differences from the earlier version clause by clause, and names the regulations that still contain the old amount.
5. **Hides that a closed document exists**: Department permissions are applied before the search. Closed documents do not show in the number of findings, and they do not influence the word weights of the search.

![The page "Checks" with contradictions between clauses](docs/img/en/checks.png)

## Running it

Windows: extract the zip and double-click `Start_ShiruBase.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/03-shirubase
python -m shirubase
```

Your browser opens `http://127.0.0.1:8767/`. 22 documents of a fictional company are included, so you can try it at once.

## Measured results

Measured on 22 December 2026 on a cloud PC without a GPU (4 cores, 15.7 GB of memory). The models are Qwen3.5 4B (2.7 GB) and, for the search by meaning, EmbeddingGemma 2 (0.3 GB).

The questions and regulations were written by a generative AI that had not seen the program. Material used for tuning was kept apart from material that was measured only once, at the end. The results below are from that one final run, unless a row says something else.

**Answers to questions** (49 new questions about the sample regulations, including casual wording, past dates, regulations of one department only, and things the regulations do not cover):

| | Result |
|---|---|
| Found the right clause (among the first 3) | 37 of the 41 questions that have an answer |
| Gave the right answer and the right clause | 38 of 49 (78%) |
| Said that nothing was found when the regulations do not cover it | 7 of 8 |
| Right clause in first place when only words are compared (another 43 questions, which were also used for tuning) | 22 of 43. Search by meaning: 38 of 43 |

- 11 answers were wrong. In 5 cases the app said that nothing was found, although the answer is there. In 5 cases the answer was wrong or incomplete. The remaining one was counted as wrong because of a difference in notation.
- The clauses always appear word for word below the answer. Please check amounts and days there.
- One question takes 10 to 20 seconds.

**Contradictions between regulations** (each test company is fictional and has 9 documents with 12 contradictions, plus pairs that look similar but do not contradict each other):

| | Found | Wrong findings |
|---|---|---|
| First run (2nd company, not used for tuning) | 7 of 12 | 8 |
| After the fixes, on a new 3rd company: shown as "Contradiction" | 7 of 12 | 2 |
| The same 3rd company, including "Suspicion" | 10 of 12 | 7 |

- In the first run, many wrong findings were pairs of clauses about two different matters. So pairs that are not similar enough are now shown separately as "Suspicion", and the program also checks that the two clauses really differ.
- The two contradictions it missed are "reserved seat or unreserved seat" and "who carries the goods in, the driver or an employee". The numbers and the names of departments and positions do not differ there, so the program did not notice the difference.
- Reading 48 pairs took 16 minutes, about 20 seconds for each pair. The most similar pairs come first, so the result is useful even if you stop early.

**The checks of versions and references** are pure calculation. They find all the problems planted in the sample (a clause with new content, a missing clause, a renamed regulation, an expired document). But this is a result on a self-made sample.

## How it works

```
Regulations (Word, PDF, Excel, text) ─ split into clauses ─ read number, start date, end date
                                                 │          and who may see it
                    ┌────────────────────────────┴────────────────────┐
                    │                                                 │
Question                                           Checks
 1. Which date is meant? (calculated)               1. Pick pairs of similar clauses (calculated)
 2. Keep only the clauses that are valid on         2. The model reads one pair at a time
    that date and open to this department              and copies out two sentences
 3. Search by meaning                               3. The program checks that both sentences
 4. The model reads the clauses and answers            exist and really differ
 5. Check the answer against the clauses
```

- The splitter understands the usual ways to number clauses in Japanese documents: 「第7条」 (Article 7), "3.2", a heading in brackets on the line above, and numbers written in kanji. Numbers that Word adds automatically are not stored as text in the file. The app counts them in the same way as Word does.
- The model for the search by meaning is EmbeddingGemma 2 (0.3 GB). It was chosen by comparing three methods with 50 Japanese questions.
- When two models ran at the same time on a PC with 4 cores, their threads waited for each other and the speed fell to 0.4 tokens per second. The search model now gets half of the cores and a low priority. This brought the speed back to 4.7 tokens per second.
- The idea of citing by clause number comes from the earlier project PaperLens (no. 03 in [1219](https://github.com/yirenqiao/1219)).
- Docling was considered for reading PDFs. It needs PyTorch, which is too large for the double-click version, so it is not used.
- Other software can look up clauses through MCP (`/mcp`). This is limited to regulations that are open to everybody and not confidential.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/03-shirubase/tests
python apps/03-shirubase/scripts/quality.py search B         # which clause is found
python apps/03-shirubase/scripts/quality.py answers B        # are the answers right (needs a model)
python apps/03-shirubase/scripts/quality.py conflicts final  # contradictions (needs a model)
```

The tests check that:

- the names, texts and number of another department's regulations never appear, neither in answers nor in the checks
- a person who may not see the new version is not told that the old version is "Valid"
- quotes invented by the model are not shown
- the original files in the folder are not changed
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- The check of whole sentences compares words, so it works only when the answer and the regulations are both in Japanese. With an answer in English or Chinese, the program checks the source numbers and the figures, but not the sentences.
- It does not find every contradiction. It misses a difference that is not a number, a person in charge, a permission or an order of steps. Contradictions that involve three or more regulations are also hard for it.
- An answer points to a clause. It is not legal advice, and it is not the final decision of the company.
- It does not calculate amounts or combine conditions.
- It cannot read PDFs that are only scans. It may read fine conditions in tables wrongly.
- There is no login. "Viewing as" only lets you try how departments are separated. For use in a company, it has to be connected to the employee sign-in.
- It does not rewrite regulations. It only shows what to change.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version was only checked with Wine on Linux. It still has to be checked on real Windows and on a PC with a GPU.
