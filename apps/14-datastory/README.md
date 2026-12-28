# DataStory

**It turns a table of plain numbers into a web article that people read.** It looks for the changes worth telling in an Excel or CSV table, and makes one HTML file, opened with a double click, whose charts move as you scroll.

The interface, the sample tables and the articles are in English, Japanese or Chinese. Most of the tables in the measurement below are Japanese.

日本語: [README.ja.md](README.ja.md)

![One scene of a finished article: the line of the aquarium drops in June 2025](docs/img/en/chapter.png)

**Press any number in the article to see the original cells and the formula.** A program does the calculation, not an AI. When you edit the text, the program checks at once whether the numbers still agree with the table.

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **Finds what is worth telling**: it looks for 13 kinds of movement, such as a sudden drop, a one-off movement, one group overtaking another, the group that moved the whole, a movement against the trend, a season, or two measures that move apart. The most interesting ones come first as chapters. Numbers with a season are compared with the same month of the year before, not with the month before.
2. **The charts move with the text**: as you read on, the line grows, only the line that matters gets a colour, and bars change places. There is no movement for decoration. For people who have set "reduce motion", nothing moves.
3. **Every number leads back to its cells**: press a number to see the formula, the addresses of the cells used and the original rows. The number is calculated again on the reader's screen too, and the article shows whether the two agree.
4. **Checks the numbers in the text**: it is not enough that a number is somewhere in the table. If you write "the Morning market had 17,861 visitors" and that number belongs to the aquarium, it is stopped. The program looks at whose number it is, when, up or down, and the unit, and shows the correct number. You cannot export while a number does not agree.
5. **Numbers that are not in the table, and reasons**: you can use a number such as "opened 52 years ago" if you write where it comes from. It is marked in the article as well. A reason such as "because of ..." is not in the table, so the program points it out.
6. **Rewrites the wording with AI** (optional): sentences rewritten by the AI go through the same check. A sentence that does not agree is not used. The original stays, and the reason is shown.

![Checking a number: 17,861 belongs to the aquarium, not to the market](docs/img/en/check.png)

## Running it

Windows: extract the zip and double-click `Start_DataStory.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/14-datastory
```

```bash
python -m datastory
```

The browser opens `http://127.0.0.1:8778/`. Three fictional samples are included (a monthly table, a summary table with the fiscal years side by side, and a table without dates).

## Measured results

Generative AI that had not seen this program made 24 tables of the kind found in Japanese workplaces (18 Japanese, 4 English, 2 Chinese). They include title rows, total rows, merged cells, Japanese era years (years counted by the reign of the emperor) and months that are only partly filled. Each table comes with "changes worth telling" that were planted on purpose, and with sentences that mix correct and wrong numbers. I used 12 tables for tuning. The other 12 were measured **only once**, after the rules were frozen (27 December 2026, without AI).

| On 12 tables it had never seen | Result |
|---|---|
| Changes that must be told: put into the article | 24 of 34 (71%) |
| Changes that would be good to tell: put into the article | 7 of 9 |
| Wrong numbers in the text: stopped | 71 of 72 |
| Correct numbers: stopped by mistake | 27 of 126 (21%) |
| Numbers in the sentences it wrote itself: traced back to a calculation | 393 of 393 |

- Of the 10 changes it missed, 6 are from two tables whose dates it could not read: "令和3年産" (harvest of the year Reiwa 3, which is 2021) and "03/01/2022". More than half of the 27 numbers stopped by mistake are from these two tables as well.
- After seeing the results, I corrected the weak points. On the same 12 tables, the current version finds 32 of 34 changes that must be told, stops 72 of 72 wrong numbers, and stops 1 of 126 correct numbers. **These numbers were taken after seeing the answers, so they do not show how well it works on new tables.**
- The sentences were made from fixed patterns. Expect lower results for sentences that people write freely.

You can repeat the measurement with `python apps/14-datastory/scripts/quality.py b`. The tables and answers are in `tests/tables`.

**When an AI rewrites the wording** (Qwen3.5 4B, a PC without a GPU, 4 cores, 15.7 GB of memory): it rewrote 107 passages in the 27 chapters of 5 samples (3 Japanese, 1 Chinese, 1 English).

- 99 passages were used and 8 were stopped. One chapter took 21 seconds on average.
- Of the 8 that were stopped, 4 were real mistakes (1 sentence with the wrong period, 3 sentences in which it was no longer clear whose number it was). The other 4 were sentences that cannot be called wrong.
- I read the 99 passages one by one, and 1 was wrong ("January is about 1.6 times August", with the comparison the wrong way round). I corrected the program so that it checks this direction too. The original sentence stays in such a case, so the article has no gaps.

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

- **A number is kept as a formula**: the program does not keep the text "6.3%". It keeps the formula "change between the total of fiscal year 2025 and the total of fiscal year 2023", and the list of cells used. Python, and the JavaScript inside the article, calculate the same formula separately. Tests confirm that they agree for all samples.
- **The check reads the sentence first, then calculates**: from the sentence it reads the group, the period, the kind of number and the direction. It calculates the possible values and compares them with the number that is written. It is not enough that the same number is somewhere in the table.
- **The HTML file does not connect to anything**: an exported file loads nothing. It contains a setting (Content-Security-Policy) that allows only its own two scripts and forbids all communication. Only the columns that were used go into the article as rows. You can also leave the rows out.
- **Charts are drawn with D3**: there are six kinds: line, bar, increase and decrease, 100 squares, colours by month, and scatter. They use only two colours and grey. The colours were checked by calculation for contrast and for different colour vision.
- **Text in the table stays text**: if a cell contains HTML, it does not run.

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/14-datastory/tests
```

What they confirm:

- 18 ways to write a period.
- The cell addresses stay correct in tables with titles, totals, merged cells and headings in two rows.
- Total rows are not counted twice, and months that are only partly filled are left out.
- The check of 24 kinds of sentences.
- For the 3 samples in 3 languages, all numbers in the program's own sentences can be traced back to a calculation.
- The results for the 24 tables do not get worse than before.
- If the AI invents a number or a reason, it does not get into the article. The AI does not change text that a person has edited.
- Python and JavaScript calculate the same values.
- Characters typed while the program is saving are not lost.
- Every operation on the screens (PC and smartphone sizes), use with the keyboard only, display with the motion stopped, and display without JavaScript.

## What it cannot do

- **It does not know the reasons.** They are not in the table. At the end of the article, under "What this data cannot tell", it lists what people should find out.
- **It misses changes that should be told.** On tables it had never seen, it missed 3 in 10. People decide what is important.
- **The check is limited by how well it reads sentences.** When a sentence does not name the group or the period, or says it indirectly, the check may stop a correct number or let a mistake pass. It does not check sentences without a number, such as "only the market grew".
- It guesses the meaning of a column (a number to add up, or a number to average) from its name. Always look at this on the page "How the file was read". For rates it uses a simple average without weights.
- The tables in the measurement are fictional. **It has not been tried with tables from a real workplace yet.**
- You cannot add maps, photos or videos. The program chooses the kind of chart.
- One article uses one sheet. It cannot join several tables. The limit is 100,000 rows and 30 MB.
- If you give somebody an article that contains the original rows, they can read those rows. You can leave them out when the article goes outside the company.
- For screen readers, only the structure and the names were checked with automated tests. It has not been tried with a real screen reader yet. Smartphones were also checked only by changing the size of the browser window.
- It is made for one person on one PC. There is no login, and no server for publishing.
- The version that starts with a double click was only tested under Wine on Linux. A check of the screens on a real Windows PC is still to come.

## Sources and licence

- The charts use [D3](https://github.com/d3/d3) (ISC License, Copyright 2010-2023 Mike Bostock). The licence text is also in every exported article.
- The code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI. The tables and sentences for the measurement are fictional too, and were made by generative AI.
