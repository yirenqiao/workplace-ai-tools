# InsightDesk AI

**Ask, and get a table and a chart.** The app turns a question in everyday words into one plain sentence that says what will be calculated. You check that sentence, then it calculates. Every figure is calculated in two ways and compared.

The interface is in English, Japanese and Chinese. The sample is the order book of a made-up British wholesaler. Questions are understood best in English and Japanese.

![Sales by branch compared with last year, as a chart and a table](docs/img/en/result.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#insightdesk"><img src="docs/intro.en.png" width="440" alt="Video: InsightDesk AI in 54 seconds"></a>

Video: [InsightDesk AI in 54 seconds](https://yirenqiao.github.io/workplace-ai-tools/#insightdesk), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

## What it does

1. **You check before it calculates**: Write "Sales by branch last month, compared with last year". One sentence says which table, which period and which rows it will use, and what it will calculate. You can change what is wrong. Words of the question that were not used are listed in a yellow box.
2. **AI does not calculate**: The program makes the SQL from the conditions. It does the same calculation again in Python and shows a red box if even one figure differs.
3. **Learns the words of your company**: The in-house model is asked only about words that the rules do not know, such as "couriers" (the expense type Delivery) or "loo roll" (the product Toilet rolls 48 pack). It first writes down what the word means, and then it can only choose things that are really in the table, or say that the table has nothing about it. A reading that a person confirmed goes into a dictionary, and from then on no AI is needed for it.
4. **Tidies up messy Excel files**: It handles title lines, merged cells, total rows, dates in different styles (03/11/2026, 4-Nov-26, 12 November 2026), amounts such as "£1,250.00", "(£96.00)" or "12 boxes", and one customer written in three ways. It shows every change. It adds up the written totals again and tells you if they do not match.
5. **Drafts the monthly report**: It calculates what moved the result, and points out rows that look entered twice or have a digit too many. AI drafts the text, but sentences whose figures or names do not match the facts are left out. Guesses about reasons stand apart under "To confirm".

## Running it

Windows: extract the zip and double-click `Start_InsightDeskAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/04-insightdesk
python -m insightdesk
```

Your browser opens `http://127.0.0.1:8768/`. The orders (about 8,000 rows) and overheads of a made-up company are included, so you can try it at once.

## Measured results

Measured on 28 December 2026 on GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU). The model is Qwen3.5 4B (2.7 GB).

**Reading questions**: A generative AI wrote two sets of 60 questions with the right answers. It saw only the names of the columns, the names in the tables and a few rows, but neither the rules nor the code. A little more than a third of the questions are hard (three or more parts, such as a period, a split and a condition). Set A was used to improve the rules and the instructions for the model. Set B was run once, after that. A program graded the results.

| Questions | Rules only | Rules and model |
|---|---|---|
| Set A, first run, before the rules were changed because of it | 46 of 60 | not measured |
| Set A, after the rules were changed | 59 of 60 | 60 of 60 |
| **Set B, the one final run** | **53 of 60** | **54 of 60** |

The same program ran over set B once more on another of these machines, after all apps had been put together: 53 of 60 with the model. In one question the model took "commission" for a sales person. So on these questions the model brought no reliable gain over the rules.

In the first run with the model, 6 questions of set B were read wrongly:

- Three came with a yellow box that names the words that were not used: "leave the hotels out" was read as "only the hotels", "compared to week before" was not taken as a comparison, and "the 3 most expensive months" was not split by month.
- One only came with the note that the question names no figure, so the sales were used: "how many drums of floor polish" should have given units.
- Two came without any hint: "revenue per customer at each branch" was split by customer and branch, instead of dividing by the number of customers, and "takings from items priced at £30 or more" was split by product, which nobody had asked for.

Two questions that were read correctly had a needless yellow box. The rules and the instructions for the model were not changed after this run. The model was asked for 13 of the 60 questions. On average a question took 3.9 seconds with the model and less than 0.1 seconds with rules only.

**Words that no rule knows** (for example "salaries" → Staff costs, "the lawyers" → Vennholt Solicitors; 22 words that were not used when the instructions for the model were adjusted):

| | Read correctly |
|---|---|
| Words that mean something in the table | 7 of 13 |
| Things that are not in the table (discounts, reviews, the exchange rate and so on), recognised as "not there" | 8 of 9 |

So the model is a help, not something to rely on: for 2 words it chose a wrong product, for 4 it said that the table has nothing about them, and it took "business trips" for a branch. The reading is always shown on the screen before the calculation. Such a question took about 14 seconds on average.

**Monthly report**: For the sample orders (about 8,000 rows), the figures were ready in about one second and the text in about 60 to 100 seconds. The calculation without AI found all the planted events: a lost customer, a new customer, 3 rows entered twice, 1 row with a digit too many, 4 rows without a sales person, and a rise in delivery costs. In the last run (5 reports in English), all 15 sentences of the summaries passed the check of figures and names. The guesses about reasons were general ones, such as higher fuel prices.

**Japanese**: The older rule set for Japanese is still there. It reads all 130 questions of its own collection correctly, but those questions were used to improve it. When 60 of them were new (22 December 2026), it read 48 of these correctly. Japanese and Chinese questions with the model were not measured again for this version.

## How it works

```
Question ─ read by rules ─ only unknown words ─ dictionary ─ model (picks from what is in the table)
                │                                              │
                └──────────── conditions (plan) ←──────────────┘
                                  │ a person checks one plain sentence
                                  ├─ make SQL, calculate in SQLite ─┐
                                  └─ same conditions, in Python ────┴─ compare ─ table, chart, Excel
```

- English has a rule set of its own ([words_en.py](insightdesk/words_en.py)). It replaces everything it recognises by a tag: "Top 10 customers in Dunmere by profit last quarter" becomes "top 10 `<column>` in `<name>` by `<figure>` `<period>`". The patterns for the sentence only have to know the tags, and whatever is left over ended up nowhere.
- What a column is (customer, branch, net amount, quantity) is judged by its name ([roles.py](insightdesk/roles.py)).
- Periods are worked out by calculation, for example "Q3", "the first half of this financial year", "the last 6 months" and "since April". The business year starts in April; you can change that in the settings.
- The SQL runs on a separate read-only connection. Only one statement is allowed, for up to 15 seconds, and the functions are limited. The same applies to SQL that you change on the screen.
- The model receives the names of the columns, some of the words in the table, the question, and the fact sentences of the monthly report. It never receives the rows of the table. The app does not use a commercial API.
- Reading values and running SQL safely are based on the earlier project InsightDesk ([1219](https://github.com/yirenqiao/1219)).
- Other software can ask for totals through MCP (`/mcp`). Rows are not given out, and "Confidential" tables are not visible.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/04-insightdesk/tests
python apps/04-insightdesk/scripts/quality.py           # grades the English questions with rules only
python apps/04-insightdesk/scripts/quality.py words     # words that no rule knows (needs a model)
python apps/04-insightdesk/scripts/quality.py japanese  # the 130 Japanese questions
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
- A limit counts for single rows ("orders over £500"). It cannot select by a sum ("customers who spent over £5,000"); it then lists the number in the yellow box.
- It covers English and Japanese questions in the most detail. For Chinese it only knows common expressions.
- A date such as 03/11/2026 is read with the day first, unless another date in the same column shows that the month comes first. If nothing in the column tells, the app says so.
- A question cannot join two tables. You can do that by writing SQL.
- It does not forecast. It does not know why something went up or down, only where.
- It finds rows with a digit too many by comparing them with the usual values of the same product. It does not find small mistakes.
- There is no login or permission management. This version is for trying it on one PC.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux. It still has to be checked on real Windows and on a PC with a GPU.

Generative AI was used in the development.
