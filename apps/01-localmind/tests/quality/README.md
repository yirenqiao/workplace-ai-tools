# Test material

Written with generative AI by a separate writer who knew the task and the six sample documents, but neither the program nor its rules. All companies and people are made up. "Today" is 22 December 2026.

- `questions_A.json`, `questions_B.json`: 30 questions each about the sample documents. 8 of them are not answered in any document.
- `company_A`, `company_B`: six documents of a small company, with `gold.json`: 4 contradictions, the tasks with a deadline, and the totals (3 of them wrong).

- `company_C1`, `company_C2`: five documents each, with tasks and totals only.

Set A was used while the rules were written. Set B was run once, after the rules were final. After that the rule for tasks was extended, and set C, from another separate writer who did not see sets A and B either, was run once; three faults seen there were corrected afterwards. `scripts/quality.py` runs all of them.
