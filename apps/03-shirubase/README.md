# ShiruBase

**Answers the question "which company rule really applies?"** Ask in your own words, and the answer names the clause in the version that is valid today. It also finds contradictions between policies, references that lead nowhere, and documents that are out of date.

The interface is in English, Japanese and Chinese. The app reads policies written in English or Japanese. The sample documents are English.

![An answer with its clauses, a coming change and a contradiction](docs/img/en/answer.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#shirubase"><img src="docs/intro.en.png" width="440" alt="Video: ShiruBase in 47 seconds"></a>

Video: [ShiruBase in 47 seconds](https://yirenqiao.github.io/workplace-ai-tools/#shirubase), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

## What it does

1. **Uses the right version**: The program works out from the start and end dates which version is valid on a day. Write "I stayed in Edinburgh last December" and it answers from the version of that time. It also tells you what will change next April.
2. **Finds contradictions**: It shows two clauses side by side, for example "the policy says within 7 days, the guide says within 10 days". It gives a hint which one normally takes precedence, based on the kind of document and the date.
3. **Finds broken references**: It looks for references to a clause that is gone, to a policy that was renamed, and to a section that says something else since a revision ("as set out in section 9 of the Travel and Expenses Policy"). This does not use AI.
4. **Shows what a revision touches**: It lists the differences from the earlier version clause by clause, and names the documents that still contain the old amount.
5. **Hides that a closed document exists**: Department permissions are applied before the search. Closed documents do not show in the number of findings, and they do not influence the word weights of the search.

![The page "Checks" with contradictions between clauses](docs/img/en/checks.png)

## Running it

Windows: extract the zip and double-click `Start_ShiruBase.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/03-shirubase
python -m shirubase
```

Your browser opens `http://127.0.0.1:8767/`. 25 documents of Brackenmoor Trading Ltd, a made-up British wholesaler, are included, so you can try it at once.

## Measured results

Measured on 28 December 2026 on GitHub's standard Linux machine: 4 threads, 15.3 GB of memory, no GPU. The models are Qwen3.5 4B (2.7 GB) and, for the search by meaning, EmbeddingGemma 2 (0.3 GB). All material is English.

Who wrote the material:

- **Set A and set B** were written by generative AI that had not seen the program, its rules or its prompts: 50 questions about the sample policies and one made-up company with 9 documents in each set. Set A was used to improve the program. Set B was used once, after the rules had been fixed.
- **An earlier set** (102 questions, two more companies) was written by the generative AI that worked on the program, before the rules for English existed. It was only used to improve the program.

**Answers to questions**, including casual wording, typing mistakes, past and future dates, documents of one department only, and things that the policies do not cover:

| | Set B (one final run) | Set A (used for tuning) |
|---|---|---|
| Gave the right answer and named the right clause, or rightly said that nothing was found | **42 of 50** (84%) | 46 of 50 |
| Found the right clause among the first 3 (questions that have an answer) | 38 of 43 | 37 of 43 |
| Said that nothing was found when the policies do not cover it | 4 of 7 | 7 of 7 |
| Right clause in first place, search by meaning | 31 of 43 | 31 of 43 |
| Right clause in first place when only words are compared (no search model) | 16 of 43 | not measured |

- 8 answers in set B were wrong. In 2 cases the app said that nothing was found although the answer is there. In 3 cases the answer came from the wrong clause or was incomplete. In 3 cases it answered something although the policies do not deal with it.
- The check of sentences finds statements that nobody wrote, for example an invented date in one answer of set B. It does not notice an answer from the wrong clause: none of the 6 wrong answers in set B was marked. The clauses always appear word for word below the answer, so please look at them.
- A small model does not answer in exactly the same way on every machine: a second run of set B, after all apps had been put together, gave 43 of 50.
- One question takes about 8 to 11 seconds on average. On the cloud PC used for development, where other programs were running as well, it was 9 to 28 seconds.

**Contradictions between policies.** Each company has 9 documents with 12 planted contradictions: 5 in figures (amounts, days, times) and 7 only in words, for example who pays or whether something is allowed. It also has 19 pairs that look similar but do not contradict each other.

| | Set B (one final run) | Set A (used for tuning) |
|---|---|---|
| Found, together | **6 of 12**, with 4 wrong findings | 12 of 12, with 4 wrong findings |
| ... of the 5 contradictions in figures | 4 | 5 |
| ... of the 7 contradictions in words | 2 | 7 |
| Shown as "Contradiction" | 3 real, 0 wrong | 4 real, 1 wrong |
| Shown as "Suspicion" | 3 real, 4 wrong | 8 real, 3 wrong |

- The gap between the two sets is large: the good result for set A does not carry over to a new company. Expect that about half of the contradictions are missed, above all those without figures.
- In set B, 5 of the 6 missed contradictions were never read by the model: they were not among the 75 pairs that the program chose. In the sixth the model named the difference, but its quotation does not stand in the clause, so the program did not show the finding.
- The first version of the English prompt called two of three pairs a contradiction (117 wrong findings in four companies used for tuning). Worked examples in the prompt, and the question which case each of the two clauses is about, brought this down to between 2 and 9 for each company.
- That a company contains no contradiction beyond the 12 was only checked by the generative AI that wrote it.
- The model needed 19 to 35 seconds for each pair, so 75 pairs take about 25 to 45 minutes. The most promising pairs come first, so the result is useful even if you stop early.

**The checks of versions and references** are pure calculation. They find all the problems planted in the sample (a section with new content, a missing section, a renamed policy, an expired document). But this is a result on a self-made sample. Reading Japanese policies was not measured again; the rules for it are the same as before, but the comparison of clauses by the model has a new prompt.

## How it works

```
Policies (Word, PDF, Excel, text) ─ split into clauses ─ read number, start date, end date
                                               │            and who may see it
                    ┌──────────────────────────┴──────────────────────┐
                    │                                                 │
Question                                           Checks
 1. Which date is meant? (calculated)               1. Pick pairs of similar clauses (calculated)
 2. Keep only the clauses that are valid on         2. The model reads one pair at a time
    that date and open to this department              and copies out two sentences
 3. Search by meaning                               3. The program checks that both sentences
 4. The model reads the clauses and answers            exist and really differ
 5. Check the answer against the clauses
```

- The splitter understands the usual ways to number clauses: "7. Accommodation" with "7.2 In London ...", "Section 7 - Accommodation", headings such as "Who can approve a purchase", and in Japanese 「第7条」. Numbers that Word adds automatically are not stored as text in the file. The app counts them in the same way as Word does.
- What can differ between two clauses is read by plain rules: amounts, deadlines, times of day, "twice a year" and "every six months", who decides, allowed or not, the order of steps. The rules for English and for Japanese are two modules with the same functions (`english.py`, `japanese.py`).
- The model for the search by meaning is EmbeddingGemma 2 (0.3 GB).
- When two models ran at the same time on a PC with 4 cores, their threads waited for each other and the speed fell to 0.4 tokens per second. The search model now gets half of the cores and a low priority. This brought the speed back to 4.7 tokens per second.
- The idea of citing by clause number comes from the earlier project PaperLens (no. 03 in [1219](https://github.com/yirenqiao/1219)).
- Docling was considered for reading PDFs. It needs PyTorch, which is too large for the double-click version, so it is not used.
- Other software can look up clauses through MCP (`/mcp`). This is limited to documents that are open to everybody and not confidential.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/03-shirubase/tests
python apps/03-shirubase/scripts/quality.py search B         # which clause is found
python apps/03-shirubase/scripts/quality.py answers B        # are the answers right (needs a model)
python apps/03-shirubase/scripts/quality.py conflicts B      # contradictions (needs a model)
```

The tests check that:

- the names, texts and number of another department's documents never appear, neither in answers nor in the checks
- a person who may not see the new version is not told that the old version is "Valid"
- quotes invented by the model are not shown
- the original files in the folder are not changed
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- The check of whole sentences compares words, so it works only when the answer and the policies are in the same language (English or Japanese). When an English policy is answered in Japanese or Chinese, the program checks the source numbers and the figures, but not the sentences.
- It does not find every contradiction: 6 of 12 in the final run. It is better at figures than at differences in words. Contradictions that involve three or more documents are also hard for it.
- An answer points to a clause. It is not legal advice, and it is not the final decision of the company.
- It does not calculate amounts or combine conditions.
- It cannot read PDFs that are only scans. It may read fine conditions in tables wrongly.
- There is no login. "Viewing as" only lets you try how departments are separated. For use in a company, it has to be connected to the employee sign-in.
- It does not rewrite policies. It only shows what to change.
- The automated tests, except the UI tests, run on real Windows in GitHub Actions. The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux. It still has to be checked on a PC with a GPU.
