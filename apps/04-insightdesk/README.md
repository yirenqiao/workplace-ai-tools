# InsightDesk AI

**Ask, and get a table and a chart.** The app turns a question in everyday words into one plain sentence that says what will be calculated. You check that sentence, then it calculates. Every figure is calculated in two ways and compared.

The interface is in English, Japanese and Chinese. The sample tables are Japanese, and questions are understood best in Japanese.

日本語: [README.ja.md](README.ja.md)

![Sales by branch compared with last year, as a chart and a table](docs/img/en/result.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF: [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **You check before it calculates**: Write "Sales last month by branch, compared to last year". One sentence says which table, which period and which rows it will use, and what it will calculate. You can change what is wrong. Words of the question that were not used are listed in a yellow box.
2. **AI does not calculate**: The program makes the SQL from the conditions. It does the same calculation again in Python and shows a red box if even one figure differs.
3. **Learns the words of your company**: The in-house model is asked only about words that the rules do not know, such as 「運送代」 (transport costs). It can only choose things that are really in the table. A reading that a person confirmed goes into a dictionary, and from then on no AI is needed for it.
4. **Tidies up messy Excel files**: It handles title lines, merged cells, total rows, dates in the Japanese calendar (令和8年 is 2026) and full-width digits, and it shows every change. It adds up the written totals again and tells you if they do not match.
5. **Drafts the monthly report**: It calculates what moved the result, and points out rows that look entered twice or have a wrong digit. AI drafts the text, but sentences whose figures or names do not match the facts are left out. Guesses about reasons stand apart under "To confirm".

## Running it

Windows: extract the zip and double-click `Start_InsightDeskAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/04-insightdesk
python -m insightdesk
```

Your browser opens `http://127.0.0.1:8768/`. The sales (about 8,000 rows) and costs of a fictional company are included, so you can try it at once.

## Measured results

Measured on 22 December 2026 on a cloud PC without a GPU (4 cores, 15.7 GB of memory). The model is Qwen3.5 4B (2.7 GB).

**Reading questions**: A generative AI that had not seen the rules wrote the questions and the correct answers. A program graded the results.

| Questions | Rules only | Rules and model |
|---|---|---|
| 60 new questions, written after the rules were made (result of the first run) | 48 (80%) | 48 (80%) |

- 12 questions were read wrongly. For 7 of them, the yellow box named words that are not part of the conditions. For the other 5 there was no warning. You can notice the mistake if you read the sentence shown before the calculation, but not if you skip it.
- After the mistakes were fixed, all 130 questions were read correctly (these 60 and the 70 that were used to make the rules). This has not been measured again with new questions.
- For normal questions, the model did not increase the number of correct readings. It only helps with the company words in the next table.

**Words that no rule knows** (for example 「愛知」 (Aichi, a prefecture) → Nagoya branch, 「チラシ」 (flyers) → advertising costs; 22 words that were not used when the instructions were adjusted):

| | Read correctly |
|---|---|
| Words that mean something in the table | 9 of 13 |
| Things that are not in the table (delivery dates, exchange rates and so on), recognised as "not there" | 7 of 9 |

The reading is always shown on the screen before the calculation. One word takes about 7 seconds.

**Monthly report**: For the sample sales (about 8,000 rows), the figures were ready in about 1 second and the text in about 60 seconds. The calculation without AI found all the planted events: a lost customer, a new customer, 3 rows entered twice, 1 row with a wrong digit, 4 empty cells and an increase in delivery costs.

During development, the text sometimes mixed two facts, for example "labour costs of the Tokyo branch are 63%". Checking only the figures does not find this. So the program now also checks which names appear together, how causes and effects are linked, whether a change goes up or down, and the language of the text. It leaves out sentences that do not fit. A reading of the Japanese, Chinese and English reports of the final version found no wrong sentence. But this covers only a few runs.

## How it works

```
Question ─ read by rules ─ only unknown words ─ dictionary ─ model (picks from what is in the table)
                │                                              │
                └──────────── conditions (plan) ←──────────────┘
                                  │ a person checks one plain sentence
                                  ├─ make SQL, calculate in SQLite ─┐
                                  └─ same conditions, in Python ────┴─ compare ─ table, chart, Excel
```

- Periods are worked out by calculation, for example 「今年度の上期」 (first half of this business year), 「直近6か月」 (last 6 months) and 「令和8年10月」 (October 2026). You can change the first month of the business year in the settings.
- The SQL runs on a separate read-only connection. Only one statement is allowed, for up to 15 seconds, and the functions are limited. The same applies to SQL that you change on the screen.
- The model receives the names of the columns, some of the words in the table, the question, and the fact sentences of the monthly report. It never receives the rows of the table. The app does not use a commercial API.
- Reading values and running SQL safely are based on the earlier project InsightDesk ([1219](https://github.com/yirenqiao/1219)).
- Other software can ask for totals through MCP (`/mcp`). Rows are not given out, and "Confidential" tables are not visible.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/04-insightdesk/tests
python apps/04-insightdesk/scripts/quality.py           # grades 130 questions with rules only
python apps/04-insightdesk/scripts/quality.py words     # words that no rule knows (needs a model)
```

The tests check that:

- the figures also agree with a third calculation (a simple sum inside the test)
- the app notices SQL that was made wrong on purpose
- SQL cannot change the data
- the model does not receive rows of the table
- wrong sentences in the monthly report are left out
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- It does not always read a question correctly. Always read the sentence shown before the calculation.
- Calculating in two ways only finds calculation mistakes. It does not find a misread question or errors in the original data.
- It covers Japanese questions in the most detail. For Chinese and English it only knows common expressions.
- A question cannot join two tables. You can do that by writing SQL.
- It does not forecast. It does not know why something went up or down, only where.
- It finds rows with a wrong digit by comparing them with the usual values of the same product. It does not find small mistakes.
- There is no login or permission management. This version is for trying it on one PC.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version was only checked with Wine on Linux. It still has to be checked on real Windows and on a PC with a GPU.
