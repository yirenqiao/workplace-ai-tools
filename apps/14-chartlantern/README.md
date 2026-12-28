# ChartLantern

**It turns a table of plain numbers into a web article that people read.** It looks for the changes worth telling in an Excel or CSV table, and makes one HTML file, opened with a double click, whose charts move as you scroll.

It reads tables as people in Britain keep them: 14/12/2026, Nov-26, w/c 14 Dec, 2025/26, £1.2m, (£1,234) for a minus, titles, totals and headings in two rows. The screen and the article can be in English, Japanese or Chinese; the three sample tables are English and made up.

![One scene of a finished article: the line of Wexcliffe Aquarium drops in June 2025](docs/img/en/chapter.png)

**Press any number in the article to see the original cells and the formula.** A program does the calculation, not an AI. When you edit the text, the program checks at once whether the numbers still agree with the table.

<a href="https://yirenqiao.github.io/workplace-ai-tools/#chartlantern"><img src="docs/intro.en.png" width="440" alt="Video: ChartLantern in 47 seconds"></a>

Video: [ChartLantern in 47 seconds](https://yirenqiao.github.io/workplace-ai-tools/#chartlantern), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

## What it does

1. **Finds what is worth telling**: it looks for 13 kinds of movement, such as a sudden drop, a one-off movement, one group overtaking another, the group that moved the whole, a movement against the trend, a season, or two measures that move apart. The most interesting ones come first as chapters. Numbers with a season are compared with the same month of the year before, not with the month before.
2. **The charts move with the text**: as you read on, the line grows, only the line that matters gets a colour, and bars change places. There is no movement for decoration. For people who have set "reduce motion", nothing moves.
3. **Every number leads back to its cells**: press a number to see the formula, the addresses of the cells used and the original rows. The number is calculated again on the reader's screen too, and the article shows whether the two agree.
4. **Checks the numbers in the text**: it is not enough that a number is somewhere in the table. If you write "In June 2024, Harbour Market had 17,861 visitors" and that number belongs to the aquarium, it is stopped. The program looks at whose number it is, when, up or down, and the unit, and shows the correct number. It also checks "the highest", "the busiest" and the like. You cannot export while a number is wrong. If the sentence does not say clearly enough what is meant ("the pool", where the table has "Swimming"), the program does not call the number wrong. It says "could not be checked", and the export asks you first.
5. **Numbers that are not in the table, and reasons**: a number such as "opened 52 years ago" cannot be checked, but you can write down who checked it. The article shows this note when somebody presses the number. A reason such as "because of the rain" or "the new menu brought them in" is not in the table, so the program points it out.
6. **Rewrites the wording with AI** (optional): sentences rewritten by the AI go through the same check. A sentence that does not agree is not used. The original stays, and the reason is shown.

![Checking a number: 17,861 belongs to the aquarium, not to the market](docs/img/en/check.png)

## Running it

Windows: extract the zip and double-click `Start_ChartLantern.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/14-chartlantern
```

```bash
python -m chartlantern
```

The browser opens `http://127.0.0.1:8778/`. Three made-up samples are included: the visitors of five attractions of a seaside town month by month, the sales of a wholesaler by product group with the financial years side by side, and fourteen delivery rounds without any dates.

## Measured results

Three writers (generative AI) who had not seen the program made 36 tables as they are kept in British offices, 12 each: dated records, cross tables with subtotals, financial years, weeks, thousands of pounds, one column of American dates per set. Each table comes with the changes worth telling, and with sentences, written freely in different voices, that mix right and wrong numbers. Set A was for tuning. Set B was measured **once** with the finished rules. It showed that far too many right numbers were stopped, so I changed the program, and then measured set C **once**, and the rules have not changed since (28 December 2026, without AI).

| On 12 tables it had never seen | Set B, first finished version | Set C, this version |
|---|---|---|
| Changes that must be told: put into the article | 25 of 39 (64%) | 32 of 36 (89%) |
| Changes that would be good to tell: put into the article | 12 of 15 | 15 of 17 |
| Wrong numbers in the text: let through | 1 of 72 | 0 of 72 (60 called wrong, 12 "could not be checked") |
| Right numbers in the text: passed | 64 of 133 (48%) | 97 of 125 (78%) |
| Right numbers in the text: "could not be checked" | there was no such answer yet | 19 of 125 (15%) |
| Right numbers in the text: called wrong by mistake | 69 of 133 (52%) | 9 of 125 (7%) |
| Sentences that claim to know a cause: marked | 16 of 24 | 17 of 24 |
| Sentences that only describe: marked by mistake | 2 of 24 | 0 of 24 |
| Numbers in the sentences it wrote itself: traced back to a calculation | 528 of 545 | 599 of 599 |

- **Changed between B and C, after the answers of B had been seen:** the answer "could not be checked" for sentences that do not say clearly whose number it is; hours, tonnes, prices per piece and counts of rows; quarters of two financial years; "two years later"; the names of measures and subtotals. Stricter than before: "rose from 5 to 3", "16% higher" where 16% is a share, and an average that is only the figure of one month.
- With these changes, set B itself gives 29 of 39 changes told, 0 of 72 wrong numbers let through, 105 of 133 right ones passed, 28 "could not be checked" and none called wrong. **These numbers were taken after seeing the answers, so they do not show how well it works on new tables.** Sets B and C have different writers, so part of the difference in the table above may come from the sets.
- The 9 mistakes in set C are sentences such as "no other shop goes above 6.5%" or "£139,815, roughly twice the £70,790 that came in as grants". Six of the 7 causes it missed use no word like "because": "The heatwave sent drinks sales soaring".

You can repeat the measurement with `python apps/14-chartlantern/scripts/quality.py en-c`. The tables and answers are in [tests/tables](tests/tables/README.md).

**When an AI rewrites the wording** (Qwen3.5 4B on GitHub's standard Linux machine, 4 threads, 15.3 GB of memory, no GPU; 28 December 2026): it was given 95 passages, in the 25 chapters of five tables of set C.

- 88 passages were used and 7 were not. One chapter took 25 seconds on average (14 to 50, depending on the table).
- Of the 7, 3 had lost a number that belongs there, and 3 were sentences that nobody would call wrong. Once the answer of the model broke off. In the first run this ended the rewriting of that table; now such a chapter keeps its sentences and the others go on.
- The 88 passages were read one by one with the help of AI. None had a false number. One heading left out that only January to November was compared, and two were clumsy English ("jumped one-off").
- In a sample table, which was rewritten as well, 1 of 25 used passages was false: an average became "the highest figure recorded". The program now refuses this wording, but others like it can still get through. Read what the AI wrote before you publish it.

In Japanese, 24 of 34 changes were told, 71 of 72 wrong numbers were stopped and 27 of 126 right ones were stopped by mistake, on 12 other tables, 9 of them Japanese (27 December 2026, before the English rules were added). Weak points were repaired afterwards. This version has not been measured with new Japanese tables.

## How it works

```
Excel, CSV ─→ read ────────────→ data cube ────────→ find changes ───→ fixed sentences and charts
              (keeps row and     (period × group     (13 kinds of                  │
               column numbers)    × measure)          rules)                       │
                                      │                                            ▼
                                      └─→ check: whose number, ←── text ─────── article
                                          when, up or down?        changed by a    │
                                                                   person or AI    │
                                                                                   ▼
                                    one HTML file (text, charts, D3, cells used, formulas)
                                                                                   │
                                                                                   ▼
                                                       calculated again on the reader's screen
```

- **A number is kept as a formula**: the program does not keep the text "6.3%". It keeps the formula "change between the total of 2025/26 and the total of 2023/24", and the list of cells used. Python, and the JavaScript inside the article, calculate the same formula separately. Tests confirm that they agree for all samples.
- **One date does not decide, the column does**: 04/05/2026 can be April or May. If one cell of the column has a 13 or more, that settles the order for all of them; otherwise the day comes first. "14 Dec" gets its year from the title, and dates seven days apart are read as weeks. What was assumed is shown on the page "How the file was read".
- **The check reads the sentence first, then calculates**: from the sentence it reads the group, the period, the kind of number and the direction. "Wexcliffe overtook Dunmere, with £290,000 against £150,000" gives each amount its own branch. It calculates the possible values and compares them with the number that is written. It is not enough that the same number is somewhere in the table.
- **The HTML file does not connect to anything**: an exported file loads nothing. It contains a setting (Content-Security-Policy) that allows only its own two scripts and forbids all communication. Only the columns that were used go into the article as rows. You can also leave the rows out.
- **Charts are drawn with D3**: there are six kinds: line, bar, increase and decrease, 100 squares, colours by month, and scatter. They use only two colours and grey. The colours were checked by calculation for contrast and for different colour vision.
- **Text in the table stays text**: if a cell contains HTML, it does not run.

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/14-chartlantern/tests
```

What they confirm:

- 53 ways to write a period, 9 columns of dates that are only clear as a whole, 16 ways to write a number in a cell.
- The cell addresses stay correct in tables with titles, totals, merged cells and headings in two rows.
- Total rows are not counted twice, income and spending are not added up, and months that are only partly filled are left out.
- The check of 60 English and 24 Japanese sentences, and which English sentences count as a claim of a cause.
- A number that could not be checked is not called wrong; the export asks first, and the article says so.
- For the 3 samples in 3 languages, all numbers in the program's own sentences can be traced back to a calculation.
- The results for the measured tables do not get worse than before.
- If the AI invents a number, a reason or a superlative, it does not get into the article. The AI does not change text that a person has edited.
- Python and JavaScript calculate the same values.
- Characters typed while the program is saving are not lost.
- Every operation on the English screens (PC and smartphone sizes), use with the keyboard only, display with the motion stopped, and display without JavaScript. One run each with the screen in Japanese and in Chinese.

## What it cannot do

- **It does not know the reasons.** They are not in the table. At the end of the article, under "What this data cannot tell", it lists what people should find out.
- **It misses changes that should be told.** On tables it had never seen, it missed 4 of 36. People decide what is important.
- **The check is limited by how well it reads sentences.** It knows the names in the table and short forms of them ("the aquarium"), but not other words for the same thing: if the table says "Swimming" and you write "the pool", it says "could not be checked". In the last measurement this happened to 15% of the right numbers, and another 7% were called wrong by mistake. Apart from "the highest" and the like, it does not check sentences without a number, such as "only the market grew".
- A detail of a single row of a long list ("one order on 17 September") cannot be checked when the program has added the rows up by month.
- It overlooks a claimed cause, above all without a word like "because" ("The heatwave sent sales soaring"): 7 of 24 in the last measurement.
- "FY2026" can mean the year that starts or the year that ends in 2026. The program keeps what the table writes. If a sentence mixes the two ways, it takes FY2026 as April 2026 to March 2027.
- It guesses the meaning of a column (a number to add up, or a number to average) from its name. A column "Sales" without a £ stays without a unit, because it could be pieces. Always look at this on the page "How the file was read". For rates it uses a simple average without weights.
- The tables in the measurement are made up. **It has not been tried with tables from a real workplace yet.**
- You cannot add maps, photos or videos. The program chooses the kind of chart.
- One article uses one sheet. It cannot join several tables. The limit is 100,000 rows and 30 MB.
- If you give somebody an article that contains the original rows, they can read those rows. You can leave them out when the article goes outside the company.
- For screen readers, only the structure and the names were checked with automated tests. It has not been tried with a real screen reader yet. Smartphones were also checked only by changing the size of the browser window.
- It is made for one person on one PC. There is no login, and no server for publishing.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux.

## Sources and licence

- The charts use [D3](https://github.com/d3/d3) (ISC License, Copyright 2010-2023 Mike Bostock). The licence text is also in every exported article.
- The code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI. The tables and sentences for the measurement are made up too, and were written by generative AI.
