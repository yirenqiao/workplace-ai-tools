# Test plan and report

What is tested in these 14 applications, how, what was found, and what is still open. State: 28 December 2026. The tests and this report were written with the help of generative AI.

## What could go wrong, and what is done about it

The plan starts from the damage, not from the code. The first three rows decide whether an application may be published.

| Risk | Damage | How it is tested |
|---|---|---|
| A confidential document leaves the PC | cannot be undone | The gateway is called with every kind of confidential text and every setting, against a fake server that records what arrives. A second case with harmless text shows that the recording works |
| The application changes, sends or deletes something nobody approved | data lost, money lost | FlowForge: a run is killed at every single step and has to restore the folder. 300 random flows are run and undone. AgentGate: 80 attempts to get past the approval |
| The answer is wrong and looks right | wrong decision | Blind measurements with material the program has never seen. The result, also a bad one, stands in the README |
| A figure is calculated wrongly | wrong report | InsightDesk calculates every total in SQL and in Python and compares them. MacroRescue compares cell by cell |
| Damaged or hostile files | crash, attack through a file | Broken archives, huge pictures, formulas in names, paths that lead outside the folder |
| The page cannot be used on a phone, with a keyboard, or in one of the three languages | people are shut out | Browser tests at computer and phone size; a test that every text exists in every language |

## Levels of testing

| Level | Tool | When | Size |
|---|---|---|---|
| Rules and calculations | pytest | every push to `main`, on Linux and Windows | see the table below |
| Whole application in a real browser | Playwright | every push to `main`, on Linux | see the table below |
| Storage engine | cargo test | every push to `main` | 74 tests |
| Windows package | `scripts/try_windows.py` | before every release | the zip is extracted on a real Windows, started with a double-click file, and has to answer in English |
| Blind measurement | `scripts/quality.py` in each application | each set once, after the rules were committed | from 14 questions (manuals of HelpDesk AI) to 660 pairs of questions (StrataDB) |
| Secrets in the repository | gitleaks | every push to `main` | whole history |

The language model is replaced by a stand-in for the automated tests. It gives fixed answers, and in a second mode wrong ones: invented numbers, invented sources, advice that follows an order hidden in a mail. The application has to notice.

## Results

Full run on 28 December 2026 on GitHub's Linux machines: **3,267 passed, 0 failed.**

| Application | Tests | | Application | Tests |
|---|---|---|---|---|
| shared parts (ai-core) | 540 | | BreachLantern | 161 |
| LocalMind | 108 | | FlawLantern | 134 |
| HelpDesk AI | 119 | | FlowForge AI | 430 |
| ShiruBase | 135 | | PulseWatch AI | 158 |
| InsightDesk AI | 257 | | AgentGate | 178 |
| MacroRescue | 179 | | StrataDB | 144 |
| InvoiceLantern | 304 | | ChartLantern | 297 |
| AnswerLantern | 123 | | **Total** | **3,267** |

The same day on real Windows (GitHub Actions, all tests except those in the browser): **3,175 passed, 0 failed**, and all 74 tests of the storage engine.

A few tests are skipped where something is missing, for example a real Windows or the Rust engine.

## Defects that the tests found

| Found by | Defect | What was done |
|---|---|---|
| Slow typing in a real browser | In eight applications, text could disappear while it was being typed, because the page was drawn again after another value had been saved | Fields are not replaced any more while the page is drawn, and values are saved one after the other. One test for each application; each fails with the version before |
| Browser test on a phone | The dates under a chart in HelpDesk AI made the page wider than the screen | The labels share the width of the chart equally and cannot push the page any more. The repair is in the shared style, so it holds for all applications |
| Browser test on a slow machine | One button of the first start had a name that contained the name of another one, and the test pressed the wrong one. A person who reads quickly could do the same | New name, and a test that no name of these buttons contains another |
| Review of the tests | In four applications, the test for "confidential text is not sent" could never fail, because the program ignored the address of the test server | The tests use a connection that reaches the test server, and a harmless text shows that they can fail |
| Blind measurement | AnswerLantern said "evidence found" 33 times with AI, and 13 of these were wrong (8 of 16 without AI) | It no longer proposes a "yes". It shows the passage, and a person decides |
| Blind measurement | InvoiceLantern found only 11 of 18 differences between order, delivery note and invoice, and did not say what it had not compared | 18 of 22 on new groups, with 5 wrong reports (4 before). The page now says which lines could not be compared, and in none of the 12 groups with differences did it say that everything fits |
| Blind measurement | BreachLantern raised 7 false alarms in 6 made-up companies | After two rounds of repairs: 5 in the next set of 6 companies, 0 in the one after that |

## When a test may be changed

- A failing test is explained first. It is changed only when the expectation was wrong, and the commit says why.
- No test is skipped to make a run green.
- After a blind measurement, the rules are not adjusted to its answers and then measured with the same material. New rules need new material.

## Not tested

- Longer use on a real Windows, and any use on macOS.
- Real documents of a real company. All material is made up.
- Several people at once: the applications are made for one person on one PC.
- Load, and very old browsers.
- Commercial AI services with a paid key. They were tested against a fake server.

## Run it yourself

```bash
pip install -e packages/ai-core -e apps/12-agentgate pytest pytest-xdist playwright && playwright install chromium
pytest packages/ai-core/tests apps/12-agentgate/tests
```
