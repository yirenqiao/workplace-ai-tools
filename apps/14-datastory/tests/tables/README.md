# Blind test data for the article writer (a and b, 12 each)

**Everything in here is fictional.** Companies, organisations, places and numbers do not exist.
A generative AI made it **without seeing** the program under test or the notes of its author.

- `a/`: for tuning.
- `b/`: measured once after the rules were fixed (December 27, 2026). After that it was used to look at the results and repair weak points.

The programs that made and checked the data (`gen_*.py`, `verify_*.py`), described below, are not in this repository.

## Contents
`NN.xlsx` or `NN.csv` is the table. `NN.json` is the correct answer: the stories worth telling (`stories`) and 12 sentences whose numbers are marked as right or wrong (`sentences`).
Each set has 9 Japanese, 2 English and 1 Chinese (simplified) tables; 8 are xlsx and 4 are csv (one of them in cp932).

| Form of the table | Per set |
|---|---|
| Dated records (about 1,500 to 5,000 rows; in one, the last month is incomplete) | 3 |
| Long table by month or year | 3 |
| Cross table with the periods as column headings (with totals, subtotals, merged cells, units and notes) | 3 |
| Table with the periods going down (with merged cells for the fiscal year and full-width digits) | 2 |
| Comparison without time | 1 |

## How it was made
1. `gen_a.py` and `gen_b.py` (fixed random seed, shared part `gen_common.py`) write a table with hidden stories, and sentences calculated from the values of the table.
2. `verify_a.py` and `verify_b.py` (shared part `verify_common.py`, separate code from the generator) read the finished files again and recalculate whether each number is right, the kind of error, and whether each story is there. With no difference at all the result is `PASS`.

Needed: Python 3.12 or later, numpy, pandas, openpyxl.

## Rules for the correct answers
- `ok: true` means that the number is right when rounded to the digits that are written. A number without "about" has to be right to its last digit.
- `error`: `value` a wrong value; `subject` the value of another item (or another measure); `period` the value of another period; `direction` up and down swapped; `unit` a wrong digit or unit, or percent and points mixed up.
- One sentence can hold both right and wrong numbers. Each file has 6 sentences with an error.
- Digits of dates and periods are not in `numbers`. Numbers written as words, such as "六家" or "five", are not in it either.
- `other` in `stories` is normally the item it is compared with. In `measures_apart` and `relation` it is the name of the second measure, and in some `one_off_spike` the name of an item in another column.
- A temporary drop is a `one_off_spike` with `direction: "down"`. `period` is the time when the change began (for a rise or fall over time, the last period).

## Limits
The sentences come from templates, so they are more regular than articles written by people. The share of each kind of error is not the share in real articles either.
