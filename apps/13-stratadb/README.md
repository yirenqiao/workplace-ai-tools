# StrataDB, a memory for AI

**Never pay twice for the same question.** It remembers the answers of an AI, returns the remembered answer when the same question comes again, and shows how much API cost this saved in the last month, together with the calculation.

The interface is in English, Japanese and Chinese. The sample documents are Japanese. The sample questions and answers are in all three languages.

日本語: [README.ja.md](README.ja.md)

![API costs saved in the last month, with the formula](docs/img/en/home.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> The company, the answers and the one month of records on the screens are all fictional. The amounts are estimates.

## What matters most: never return a wrong old answer

"3 days ago" and "4 days ago", or "you can use it" and "you cannot use it": the letters are almost the same, and so is the meaning as an AI measures it. If a program returns an old answer only because two questions are similar, it makes mistakes. So StrataDB uses similarity of meaning **only to find candidates**. Then program code checks one by one whether the answer may be returned.

1. Are the **numbers, dates, names of people and things, negation, kind of question and direction** (who to whom, from where to where) all the same?
2. **"This month" and "last month"** are turned into dates, counted from the day of the question, and then compared. An answer to "the closing day of this month" from last month is not used this month.
3. Is the **document** behind the answer **unchanged, down to the last character**? When you edit a document, all answers made from it go out of use.
4. **May the person who asks now read that document?** If not, the program does not even say that a similar answer exists.
5. If only a few words differ, **it does not show the answer but asks the person**. The words that differ are marked in colour.

![A similar question: the words that differ are marked, and the person decides](docs/img/en/near.png)

A remembered answer always shows when it was made and what the question was. Press "Do not use this, ask again" to ask the AI once more.

## Measured results

**1. How often a wrong old answer was returned** (measured on 27 December 2026)

Generative AI that had not seen this program wrote 450 pairs of "questions with the same meaning" and 600 pairs of "similar questions with a different answer" (in Japanese, Chinese and English). I measured **only once**, after the rules were frozen.

| | StrataDB | Similarity of meaning only (0.95 or higher) |
|---|---|---|
| Returned an old answer to a question with a different answer (**error**) | **3 of 600 (0.5%)** | 332 of 600 (55%) |
| Answered a question with the same meaning automatically | 105 of 450 (23%) | 275 of 450 (61%) |
| Asked the person "Do you ask for the same?" for a question with the same meaning | 84 of 450 (19%) | not applicable |

- Errors by language: Japanese 2 of 320, Chinese 0 of 140, English 1 of 140.
- Only one in four reworded questions is answered automatically. The rest go to the AI. This costs money, but no wrong old answer is returned. **The very same question is always found.**
- "Do you ask for the same?" also appears for questions with a different answer: 263 of 600 (44%). The words that differ are marked in colour, but if the person decides wrongly, the old answer is shown.
- Before this, I measured the first version of the rules with another set of questions (the same number of pairs). There were 6 errors in 600 (1.0%), and 9% were answered automatically. I looked at those 6, corrected the rules, and then measured with the third set of questions, shown above.
- I also corrected the 3 errors above after the measurement. The current version makes 0 errors in all three sets of questions, 1,720 pairs in total. **These numbers were taken after seeing the answers, so they do not show how well it works on new questions.**

The questions and answers are in `tests/pairs`. You can repeat the measurement with `python apps/13-stratadb/scripts/quality.py`.

**2. Speed** (a cloud PC without a GPU, 4 cores)

| | |
|---|---|
| Two questions with the same meaning to ShiruBase (Qwen3.5 4B). The first includes starting the AI | first 42.5 seconds, second 0.3 seconds |
| Finding near ones among 10,000 vectors | Rust 1.2 ms, Python fallback 47 ms |

**3. Money saved**: 954 yen in the sample month (362 fictional uses). One question costs around 2 yen. **For a company with a few hundred short questions a month, the saving is not large.** It helps when the AI reads long documents, and when there are many questions.

## Running it

Windows: extract the zip and double-click `Start_StrataDB.bat`.

From source (in the top folder of the repository):

```bash
pip install -e packages/ai-core -e apps/13-stratadb
```

```bash
python -m stratadb
```

The browser opens `http://127.0.0.1:8777/`. Samples of a fictional company are included.

To use the Rust engine ([Rust](https://rustup.rs/) 1.89 or later is needed. Without it, a fallback does the same):

```bash
python apps/13-stratadb/scripts/build_engine.py
```

## How it works

```
question ─┬─ the very same question? ─────────────────────────────┐
          └─ up to 12 questions close in meaning (vector search) ─┴─→ compare by rules (*)
                                                                             │
      ┌────────────── different ───────────┬── only a few words differ ──────┤ all the same
      ▼                                    ▼                                 ▼
the AI reads the documents           ask the person                 document unchanged?
and answers                                                         may this person read it?
      │                                                                      │
      ▼                                                                      ▼
only answers that pass the check of                                 remembered answer + its date
sources and numbers are remembered                                  + the question of that day
      │
      ▼
StrataDB (Rust)

(*) numbers, dates, negation, kind of question, direction, words
```

- **The memory is a database of my own, written in Rust.** I took the storage part (LSM tree, write-ahead log, detection of damage and recovery, keys with an expiry time) from my earlier work [StrataDB](https://github.com/yirenqiao/1219), and added the following.
  - Support for Windows (the original ran only on Linux)
  - Vector search
  - An interface for calls from Python (9 C functions. `unsafe` is used only in this one file)
  - The answer, the index and the vector are written in **one atomic batch**. Even if the power fails in the middle, it never happens that only one of them remains.
- **It also works on a PC without the engine.** It switches to a fallback that uses SQLite from the Python standard library, and says so on the screen. If you add the engine later, it takes over the remembered answers.
- **How the saving is calculated**: (input tokens × input price + output tokens × output price) ÷ 1,000,000 × exchange rate. Only answers that a commercial API made count, each time they are used again. Answers of the in-house model count as 0 yen, and uses after which "Do not use this, ask again" was pressed are taken out. I checked the prices on the official page of each company on 27 December 2026. The exchange rate of 150 yen per dollar is only an assumption, and you can change it on the screen.

### Connecting other software

LocalMind, HelpDesk AI, ShiruBase, MacroRescue and HoshiCheck can use this memory too. **All of them are off at first.** Only the apps that you switch on under "Connect and prices" use it. When you stop StrataDB, they work as before.

- The text of documents is not passed on, only a hash.
- An old answer is compared with the current document once more before it is shown.
- Each app has its own key. Apps use each other's answers only when both have "Share answers" on. Even then, confidential answers are not passed on.

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/13-stratadb/tests
```

```bash
cd apps/13-stratadb/engine && cargo test
```

What they confirm:

- No old answer is returned when the number, date, person, negation, direction and so on differ (3 languages).
- The results for the 1,720 pairs of questions do not get worse than before.
- No old answer is returned after a document was edited or a new document was added.
- A person or an app without permission gets no answer, and is not told that one exists.
- The amounts of money follow the formula.
- The two storage engines behave the same.
- Nothing is damaged when writing stops in the middle.
- The sample works as described in all three languages, whatever day you start it.
- Every operation on the screens (PC and smartphone sizes).

The 78 tests of the engine passed on Linux, and under Wine on Linux (with the build for Windows).

## What it cannot do

- **Errors do not go down to 0.** For new questions, it returned an old answer to 0.5% of the questions that needed a different one. Check the source and the date before an important decision.
- Many questions that are worded very differently are not recognised as the same. For English and Chinese, fewer words are prepared than for Japanese, so it is mainly short rewordings that work.
- The questions in the measurement were written by generative AI. **It has not been tried with the questions of a real company yet.**
- It does not remember questions that continue a conversation ("And that one?").
- The amount saved is an estimate. The connection to commercial APIs has not been tested with a paid key. Discounts such as prompt caching are not included in the calculation.
- There is no login. "Ask as" is only a choice on the screen, and nobody checks who you are. It is made for use on one PC.
- Remembered answers are not encrypted. They are saved in the folder of the PC user, with permissions that let only that user read them.
- The Redis-compatible server of the original StrataDB is not included.
- The Windows version was only tested under Wine on Linux. A test on a real Windows PC is still to come.
- Windows has no command that forces a change of a folder to disk (fsync on a directory), so this part is left to the Windows file system.

## Sources and licence

- Japanese text is split into words with [SudachiPy](https://github.com/WorksApplications/SudachiPy) and [SudachiDict](https://github.com/WorksApplications/SudachiDict) (Apache-2.0). Synonyms come from the synonym dictionary of SudachiDict (Apache-2.0. Only the nouns were taken out and processed).
- The model for search by meaning is EmbeddingGemma 2 (Apache-2.0). It is downloaded only when the user presses the button.
- Sources of the prices: [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing), [OpenAI](https://developers.openai.com/api/docs/pricing), [Google](https://aistudio.google.com/docs/pricing) (checked on 2026-12-27).
- The code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
