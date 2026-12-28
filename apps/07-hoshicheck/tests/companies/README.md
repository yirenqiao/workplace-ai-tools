# Fictional companies for the measurement

The papers (`files/`) and the correct answers (`labels.json`) of four companies, used by `scripts/quality.py`. All companies, people, product numbers and dates are fictional.

- They were written by a generative AI that had not seen the code of this program. It was given only the criteria of the IPA and a description of each company.
- `a1`, `a2`: used for tuning during development.
- `b1`, `b2`: used once after the rules were fixed; the README shows that result. After that they were used to repair weak points, so they are no longer "papers it has never seen".
- There are three answers: `met` (the evidence is complete), `partly` (only a part) and `none` (nothing). Where the writer was unsure, `why` says so. Another person might answer some of them differently.

`tests/test_hoshicheck.py` makes sure that the results for these four companies do not get worse.
