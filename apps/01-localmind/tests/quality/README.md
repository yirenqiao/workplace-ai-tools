# Test material

Written with generative AI by a separate writer who knew the task and the six sample documents, but neither the program nor its rules. All companies and people are made up. "Today" is 22 December 2026.

- `questions_A.json`, `questions_B.json`: 30 questions each about the sample documents. 8 of them are not answered in any document.
- `company_A`, `company_B`: six documents of a small company, with `gold.json`: 4 contradictions, the tasks with a deadline, and the totals (3 of them wrong).

Set A was used while the rules were written. Set B was run once, after the rules were final. `scripts/quality.py` runs both.
