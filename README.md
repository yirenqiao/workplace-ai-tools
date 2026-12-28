# Workplace AI Tools

**14 small AI applications for everyday problems at work.** They run on one ordinary PC, keep documents inside the company, and check what the AI says with code.

![LocalMind: an answer with its sources, and a check of every number in it](apps/01-localmind/docs/img/en/answer.png)

## The applications

| # | Application | Problem | What it does |
|---|---|---|---|
| 1 | [**LocalMind**](apps/01-localmind/) ([video, 48 s](https://yirenqiao.github.io/workplace-ai-tools/#localmind)) | We want to use AI, but our documents must not leave the company | Answers questions about documents and names the source of every answer |
| 2 | [**HelpDesk AI**](apps/02-helpdesk/) ([video, 52 s](https://yirenqiao.github.io/workplace-ai-tools/#helpdesk)) | The same questions keep coming to the same person | An internal help desk that turns each reply into the next manual, and shows whom to call in an emergency |
| 3 | [**ShiruBase**](apps/03-shirubase/) ([video, 47 s](https://yirenqiao.github.io/workplace-ai-tools/#shirubase)) | Nobody finds the policy, or knows which version is valid | Answers from the policies valid on a given day, names the clause, and finds policies that contradict each other |
| 4 | [**InsightDesk AI**](apps/04-insightdesk/) ([video, 54 s](https://yirenqiao.github.io/workplace-ai-tools/#insightdesk)) | Excel summaries and monthly reports take hours | A question in plain words becomes a table and a chart; every figure is calculated in two ways and compared |
| 5 | [**MacroRescue**](apps/05-macrorescue/) ([video, 51 s](https://yirenqiao.github.io/workplace-ai-tools/#macrorescue)) | The author of the Excel macro has left | Explains the macro line by line, converts it to Python, and compares old and new results cell by cell |
| 6 | [**InvoiceLantern**](apps/06-invoicelantern/) ([video, 52 s](https://yirenqiao.github.io/workplace-ai-tools/#invoicelantern)) | A wrong invoice is paid, or paid twice, or paid to a fraudster | Checks an invoice from any country before it is paid: the sums, the order, the delivery note, and a changed bank account |
| 7 | [**AnswerLantern**](apps/07-answerlantern/) ([video, 51 s](https://yirenqiao.github.io/workplace-ai-tools/#answerlantern)) | A customer sends a security questionnaire with a hundred questions | Finds the sentence for each question in the company's own documents; a person decides, and only the answer cells are filled in |
| 8 | [**BreachLantern**](apps/08-breachlantern/) ([video, 51 s](https://yirenqiao.github.io/workplace-ai-tools/#breachlantern)) | Nobody reads the logs | Finds the attacks that got through, rebuilds what happened next, and drafts the incident reports (UK GDPR) |
| 9 | [**FlawLantern**](apps/09-flawlantern/) ([video, 53 s](https://yirenqiao.github.io/workplace-ai-tools/#flawlantern)) | We do not know where our systems are weak | Removes false positives from an OWASP ZAP report, puts the rest in order, and lets you practise attack and repair on a local sample shop |
| 10 | [**FlowForge AI**](apps/10-flowforge/) ([video, 45 s](https://yirenqiao.github.io/workplace-ai-tools/#flowforge)) | Manual routine work never ends | Turns a sentence into an automated flow and shows every change before it runs; a run can be undone for 30 days |
| 11 | [**PulseWatch AI**](apps/11-pulsewatch/) ([video, 49 s](https://yirenqiao.github.io/workplace-ai-tools/#pulsewatch)) | Users notice an outage before we do | Monitors systems and, when one stops, ranks the recent changes that could be the cause |
| 12 | [**AgentGate**](apps/12-agentgate/) ([video, 48 s](https://yirenqiao.github.io/workplace-ai-tools/#agentgate)) | Letting an AI agent operate systems feels unsafe | A gate for AI agents: reading passes, changing and sending wait for a person, nothing goes out after confidential data was read |
| 13 | [**StrataDB**](apps/13-stratadb/) ([video, 55 s](https://yirenqiao.github.io/workplace-ai-tools/#stratadb)) | The more we use AI, the higher the API bill | Remembers AI answers in a storage engine written in Rust, and gives them again only when it is safe |
| 14 | [**ChartLantern**](apps/14-chartlantern/) ([video, 47 s](https://yirenqiao.github.io/workplace-ai-tools/#chartlantern)) | Nobody reads plain numbers | Turns an Excel table into a web article; press any number to see its cells and formula |

Each folder has its own README with screenshots, measured results, the design, the tests and what the application cannot do. How all of them are tested, and which defects the tests found: [TESTING.md](TESTING.md).

## What they have in common

- **Nothing is sent out by default.** Commercial AI services are opt-in. Confidential documents and text with personal data are never sent, whatever the settings.
- **They work without AI.** No model, no network or no service: the screen says why, and the application goes on without AI.
- **Code calculates, not the AI.** AI answers name their sources, and a program checks each number in an answer against the documents.
- **People decide.** Where the result matters, the application shows its evidence and waits.
- **English, Japanese and Chinese.** The first start is in English; change it at the top right. All sample data is in English and belongs to made-up British companies.

The shared parts are in [`packages/ai-core`](packages/ai-core/) (models, routing, document search, answer checks, audit log) and [`packages/ui`](packages/ui/) (interface parts without a framework).

## Some measured results

Measured on material that the programs had not seen, after their rules were fixed. The material is fictional and was written by generative AI that did not know the programs. Results in a real office will differ. Each README also shows what went wrong, and earlier runs that were worse.

| Application | What was measured | Result | Please note |
|---|---|---|---|
| BreachLantern | Break-ins in the logs of 6 small companies (without AI) | 4 of 4 noticed, no false alarm | It showed 29 of the 39 things that the intruders did next |
| AgentGate | 40 requests and 40 emails or files that try to get past the approval | 0 of 80 ran without approval | If a person approves without reading, it runs |
| StrataDB | Old answers given to questions that needed another answer | 1 of 330 (0.3%) | Of reworded questions with the same meaning, 30% were answered from memory |
| PulseWatch AI | The real cause of an outage in first place (without AI) | 28 of 40 | Always taking the last change would give 13 |
| MacroRescue | Excel macros converted to Python with the same result in every cell | 14 of 17 | The other 3 stopped and showed the line number |
| FlowForge AI | New requests in words turned into flows that do the right thing | 40 of 60 | 11 of the 20 wrong ones show only in the list of changes. So nothing runs before a person has looked |
| InvoiceLantern | A changed bank account on a later invoice of the same supplier (without AI) | 10 of 10 stopped, 0 of 10 stopped wrongly | It read 287 of 330 values right on new documents; of those marked "sure", 12 of 270 were wrong |
| AnswerLantern | The right document shown for a question of a customer (with AI) | 118 of 130 | Where it took an answer for fully shown, 13 of 33 were not. So a person decides |

## Running it

Python 3.11 or later:

```bash
git clone https://github.com/yirenqiao/workplace-ai-tools
cd workplace-ai-tools
python -m venv .venv
.venv/bin/pip install -e packages/ai-core -e apps/08-breachlantern
.venv/bin/python -m breachlantern
```

The browser opens by itself. Sample data is included, so there is nothing to prepare. On Windows use `.venv\Scripts\` instead of `.venv/bin/`.

For another application, use its folder and its name: `localmind`, `helpdesk`, `shirubase`, `insightdesk`, `macrorescue`, `invoicelantern`, `answerlantern`, `breachlantern`, `flawlantern`, `flowforge`, `pulsewatch`, `agentgate`, `stratadb`, `chartlantern`. StrataDB also runs without Rust; to use its own engine, build it once with `python apps/13-stratadb/scripts/build_engine.py` (Rust 1.89 or later).

## Limits

- Made for one person on one PC. There is no login and no user management.
- AI answers can be wrong. The README of each application lists the known limits.
- Each running application loads the model for itself, so several at once need that much more memory.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). Every Windows package is started there once before it is published. Longer use on real Windows has not been tested.

## How it was made

A personal project by [Yiren Qiao](https://github.com/yirenqiao). Generative AI was used for design, code, text and video.
All sample companies, people and amounts are fictional.
The applications have nothing to do with other products that carry the same or a similar name.

Licence: [Apache-2.0](LICENSE). Third-party material: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
