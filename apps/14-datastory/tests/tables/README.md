# Blind test data for the article writer

**Everything in here is made up.** Companies, organisations, places and numbers do not exist.
Generative AIs made it **without seeing** the program under test or the notes of its author.

| Folder | Tables | For |
|---|---|---|
| `en-a/` | 12 British tables | tuning |
| `en-b/` | 12 British tables, by a second writer | measured once, after the rules were fixed (28 December 2026); used afterwards to repair weak points |
| `en-c/` | 12 British tables, by a third writer | measured once; the rules have not changed since (28 December 2026) |
| `a/` | 9 Japanese, 2 English, 1 Chinese table | tuning of the Japanese rules |
| `b/` | 9 Japanese, 2 English, 1 Chinese table | measured once after those rules were fixed (27 December 2026); used afterwards to look at the results and repair weak points |

The programs that made and checked the data are not in this repository.

## Contents
`NN.xlsx` or `NN.csv` is the table. `NN.json` is the correct answer: the stories worth telling (`stories`) and 12 sentences whose numbers are marked as right or wrong (`sentences`). In `en-a`, `en-b` and `en-c` there are also four sentences per table without wrong numbers (`reasons`): two claim to know why something happened, which a table cannot show, and two only describe.
In each set 8 tables are xlsx and 4 are csv.

| Form of the table | Per set |
|---|---|
| Dated records (one row per event; in one table the last month is incomplete) | 3 |
| Long table by period and item | 3 |
| Cross table with the periods as column headings (with totals, subtotals, merged cells, units and notes) | 3 |
| Table with the periods going down and the items across | 2 |
| Comparison without time | 1 |

The British tables have financial years, weeks ("w/c"), month abbreviations, one column of American dates per set, pounds in thousands or written short, brackets for a minus, notes and "Source:" lines.

## Rules for the correct answers
- `ok: true` means that the number is right when rounded to the digits that are written.
- `error`: `value` a wrong value; `subject` the value of another item (or another measure); `period` the value of another period; `direction` up and down swapped; `unit` a wrong digit or unit, or percent and points mixed up.
- One sentence can hold both right and wrong numbers. Each file has 6 sentences with an error.
- Digits of dates and periods are not in `numbers`. Numbers written as words are not in it either.
- `other` in `stories` is normally the item it is compared with. In `measures_apart` and `relation` it is the name of the second measure, and in some `one_off_spike` the name of an item in another column.
- `period` is the time when the change began (for a rise or fall over time, the last period). `FY2025` is April 2025 to March 2026.

## Limits
The sentences in `a` and `b` come from templates, so they are more regular than articles written by people. Those in the three English sets were written one by one in different voices (a manager's note, a local paper, an annual report), with other words for the same thing: they are harder to read for the program. The share of each kind of error is not the share in real articles.
