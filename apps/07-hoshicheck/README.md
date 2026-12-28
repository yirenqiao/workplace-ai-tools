# HoshiCheck

**Helps a company with its security self-assessment when a customer asks it to get a "★" (star) rating.** HoshiCheck reads the rules, lists and records that the company already has. For each of the 107 checks of ★3 (three stars), it shows the sentences that count as evidence and what is missing. At the end it fills in the official sheet.

HoshiCheck is built for one Japanese scheme: the SCS security rating of Japan's Ministry of Economy, Trade and Industry (METI) and the Information-technology Promotion Agency (IPA). The interface is in English, Japanese and Chinese. The official criteria, the official sheet and the sample papers are Japanese.

日本語: [README.ja.md](README.ja.md)

![One check: the rule on confidentiality does not cover officers, temporary staff and seconded staff](docs/img/en/check.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> This is not official software of IPA or METI. People decide whether a check is met. The app does not guarantee that a company gets a ★.

## What ★3 is

★3 is one level of SCS, Japan's national security evaluation scheme for stronger supply chains (サプライチェーン強化に向けたセキュリティ対策評価制度). It has 26 requirements, 81 criteria and 107 checks. A company can register when it meets all of them and an SCS security expert has confirmed this. Applications are planned to open in March 2027, and a registration is planned to be valid for one year. Getting a ★ is voluntary, and no particular product has to be bought (checked on [IPA's site](https://www.ipa.go.jp/security/scs/) on December 24, 2026).

## What it does

1. **Looks for evidence.** It reads Word, Excel, PDF, CSV and text files (including copies of emails, chats and notice boards). It splits them into clauses, table rows and single messages. It looks separately at four questions: Is there a rule? Was it really done? Was it done within the last year? Does it cover everybody? So it can say "there is a rule but no record" or "last done 406 days ago".
2. **Also looks for evidence against a check.** Examples are an administrator ID of a person who has left, or a network permission for a company that is no longer a business partner. These come first, marked with a red line.
3. **Reviews the answers like the expert ("Reviewer's look").** It uses the four points of view of the expert: complete, exact, in time, consistent. It looks for contradictions such as "the rule says 8 characters or more, but the PCs are set to 6" or "the answer says there are no servers, but the list has 2".
4. **Makes a plan.** It groups what is missing into pieces of work that can be done together, and calculates the order and the end date. You can download the plan as a Word file. There are also 57 draft clauses for missing rules.
5. **Fills in the official sheet.** It changes only the cells meant for answers in IPA's Excel file. The formatting and the other sheets stay as they are. The signature fields stay empty.
6. **Uses results of the other apps as evidence.** Through MCP it takes in results from apps running on the same PC, such as ShiruBase (rules in force) and MacroRescue (whether a macro contains a password).
7. **Reads the settings of PCs.** A script is included that only reads the settings for locking, password length, virus protection, autorun and updates. It changes nothing and does not collect user names.

![Reviewer's look: remarks about old records and about contradictions between answers and papers](docs/img/en/review.png)

## Running it

Windows: extract the zip file and double-click `Start_HoshiCheck.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/07-hoshicheck
python -m hoshicheck
```

The browser opens `http://127.0.0.1:8771/`. 19 papers of a fictional company are included, so you can try it at once.

## Measured results

Measured on December 24, 2026, on a cloud computer without a GPU (4 cores, 15.7 GB of memory).
A generative AI that had not seen the program wrote the papers of 4 fictional companies (63 files in total) and the correct answer for each of the 107 checks (evidence complete, incomplete, or missing). Two companies were used for tuning during development. The other two were used only once, after the rules were fixed.

**Result of that one final run** (the 2 companies not used for tuning, 214 checks, without AI):

| | Result |
|---|---|
| Same answer as the correct one, out of three (evidence found, incomplete, nothing found) | 138 of 214 (64%) |
| Evidence was really complete, among the checks shown as "evidence found" | 84 of 125 (67%) |
| Noticed that evidence was incomplete or missing | 69 of 110 (63%) |
| Showed at least one related sentence, among the checks where the papers contain something | 160 of 181 (88%) |

- **One third of the "evidence found" results were wrong.** Of these 41 errors, 36 were checks where the correct answer was "incomplete" (only a part exists). In 5 cases the app said "evidence found" although there was nothing. For this reason the app never marks a check as met by itself. It always shows the sentences it found, and a person reads them and decides.
- Even for a company used for tuning, only 50% were right at the first reading. That company passes on its rules in chats and an internal wiki, not in formal documents.
- After seeing the results, the weak points that were found were fixed. With the current version, the 4 companies match at 93%, 85%, 75% and 64%. These numbers were measured after seeing the answers, so they do not show how well the app works for a company it has never seen.
- Judging the 107 checks of one company takes less than 1 second.

**When the AI read the papers again** (Qwen3.5 4B, one try for each of the 48 checks of these 2 companies where the rules had found nothing):

| | Result |
|---|---|
| Found a related sentence, where the papers contain something | 13 of 21 (62%) |
| Answered "nothing", where the papers contain nothing | 14 of 27 (52%) |

- For half of the checks where there was nothing, it gave sentences that have little to do with the check. So sentences from the AI are only shown as candidates and are not used to judge a check.
- One check takes 20 to 50 seconds. In 1 of the 48 tries, the answer became too long and was cut off. (After that, the app was changed to use the sentences before the cut.)
- The program drops sentences that are not in the papers. Every sentence it showed is in the papers.

You can repeat the measurement with `scripts/quality.py`. The papers of the 4 companies and the correct answers are in `tests/companies`.

## How it works

```
rules, lists, records ─ split into clauses, table rows, single mails ─┐
results of the PC check ──────────────────────────────────────────────┤
other apps (MCP, 127.0.0.1 only) ─────────────────────────────────────┤
                                                                      │
  ┌───────────────────────────────────────────────────────────────────┘
  │
rules for the 107 checks (no AI)
  │
  ├─ evidence found / incomplete / nothing found, with the sentence and its place
  ├─ reviewer's look (four points of view)
  ├─ plan, draft clauses (Word)
  │
a person decides ─ official sheet of IPA (Excel)

AI: looks for sentences that the rules did not find.
    Sentences that are not in the papers are dropped.
```

- **Why the AI does not judge**: the same papers must always give the same result. The company must also be able to tell the expert which sentence an answer is based on. The AI does only three things. It looks for sentences, adapts draft clauses to the wording of the company's rules, and writes explanatory text.
- **Different kinds of sentences are kept apart**: "must" (a rule), "was done" (a record), and "is desirable" or "is planned" (not decided yet). Rules marked as "案" (draft) do not count.
- **Checking what the AI quotes**: the program checks whether each sentence from the AI is in the papers word for word. If not, it drops the sentence. In draft clauses, it points out numbers that are neither in the original draft nor in the company's rules, and places that the AI filled in by itself.
- **The text of the criteria** comes from the Excel file that IPA publishes. The file is included unchanged and is read each time the app runs. If you load a newer version of the sheet, the app shows which checks changed. The short headings, the advice on how to fix something, the assumed hours and the draft clauses were written for this app. The screen shows them separately from the official text.
- **Confidentiality**: the papers show the weak points of a company. With the initial settings, nothing is sent outside the PC. Other software can get only the number and the state of each check through MCP.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/07-hoshicheck/tests
python apps/07-hoshicheck/scripts/quality.py apps/07-hoshicheck/tests/companies/b1
```

The tests check:

- the number of checks in the official sheet, and that filling it in changes nothing else
- that all 107 checks have rules and texts
- the difference between rules and records, how one year is counted, and the end of support
- that the results for the 4 companies do not get worse than before
- that the sentences given as evidence are in the papers
- that sentences invented by the AI are dropped
- that confidential papers are not sent outside
- that no answer is lost when several are written at the same time
- that the texts in the three languages are complete
- every operation on the screen

The PC check is also run on a real Windows (GitHub Actions).

You can make the sample papers again with `scripts/make_samples.py`.

## What it cannot do

- It cannot decide whether a company meets the criteria, guarantee a ★, or replace the confirmation by an expert.
- It misses and misreads things. As measured above, one third of the "evidence found" results were wrong.
- The companies used for the measurement are fictional and were written by generative AI. It has not yet been tried on papers of a real company.
- It only sees the papers you add and the results of the PC check. It cannot know whether people really do what is written.
- It does not cover ★4.
- It cannot read PDF files that contain only images, old Word and Excel files (`.doc`, `.xls`) or photos.
- It knows the end of support only for Windows, Windows Server and Office.
- The hours of work and the savings are estimates, calculated from assumptions.
- It is meant for one person on one computer. There is no login and there are no permissions for different users.
- No SCS security expert has reviewed it.
- The double-click version has only been checked with Wine on Linux. The check of the screens on a real Windows is still to be done.

## Sources and licence

- Text of the criteria: Information-technology Promotion Agency, Japan (IPA), 「SCS-410 ★3・★4 自己評価等ガイド 別紙 アセスメントシート」 (SCS-410, guide to self-assessment for ★3 and ★4, attached assessment sheet), v1.0.1. IPA holds the copyright, and the text is not covered by the Apache-2.0 licence of this repository. The conditions are in [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md).
- All other code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
