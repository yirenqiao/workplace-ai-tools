# ShiruBase

**Answers the question "which company rule really applies?"** Ask in your own words, and the answer names the clause in the version that is valid today. It also finds contradictions between policies, references that lead nowhere, and documents that are out of date.

The interface is in English, Japanese and Chinese. The app reads policies written in English or Japanese. The sample documents are English.

日本語: [README.ja.md](README.ja.md)

![An answer with its clauses, a coming change and a contradiction](docs/img/en/answer.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF: [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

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

The program was changed from Japanese to English documents. The measurement with English material is under way.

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
- It does not find every contradiction. It is good at figures and much weaker when only the words differ. Contradictions that involve three or more documents are also hard for it.
- An answer points to a clause. It is not legal advice, and it is not the final decision of the company.
- It does not calculate amounts or combine conditions.
- It cannot read PDFs that are only scans. It may read fine conditions in tables wrongly.
- There is no login. "Viewing as" only lets you try how departments are separated. For use in a company, it has to be connected to the employee sign-in.
- It does not rewrite policies. It only shows what to change.
- The automated tests, except the UI tests, run on real Windows in GitHub Actions. The double-click version was only checked with Wine on Linux. It still has to be checked on real Windows and on a PC with a GPU.
