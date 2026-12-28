# StrataDB, a memory for AI

**Never pay twice for the same question.** It remembers the answers of an AI, returns the remembered answer when the same question comes again, and shows how much API cost this saved in the last month, together with the calculation.

The interface is in English, Japanese and Chinese. The sample documents are English. The sample questions and answers are in the language of the screen.

![API costs saved in the last month, with the formula](docs/img/en/home.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#stratadb"><img src="docs/intro.en.png" width="440" alt="Video: StrataDB, a memory for AI in 55 seconds"></a>

Video: [StrataDB, a memory for AI in 55 seconds](https://yirenqiao.github.io/workplace-ai-tools/#stratadb), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> The company, the answers and the one month of records on the screens are all fictional. The amounts are estimates.

## What matters most: never return a wrong old answer

"3 days ago" and "4 days ago", or "you may use it" and "you may not use it": the letters are almost the same, and so is the meaning as an AI measures it. If a program returns an old answer only because two questions are similar, it makes mistakes. So StrataDB uses similarity of meaning **only to find candidates**. Then program code checks one by one whether the answer may be returned.

1. Are the **numbers, dates, names of people and things, negation, kind of question and direction** (who to whom, from where to where) all the same?
2. **"This month" and "last month"** are turned into dates, counted from the day of the question, and then compared. An answer to "the closing day of this month" from last month is not used this month.
3. Is the **document** behind the answer **unchanged, down to the last character**? When you edit a document, all answers made from it go out of use.
4. **May the person who asks now read that document?** If not, the program does not even say that a similar answer exists.
5. If only a few words differ, **it does not show the answer but asks the person**. The words that differ are marked in colour.

![A similar question: the words that differ are marked, and the person decides](docs/img/en/near.png)

A remembered answer always shows when it was made and what the question was. Press "Do not use this, ask again" to ask the AI once more.

## Measured results

**1. How often a wrong old answer was returned** (measured on 28 December 2026)

For each measurement, generative AI that knew nothing about this program wrote new English questions as British staff would type them: 110 questions, 220 rewordings that ask for the same thing, and 330 look-alikes that need another answer. Each set was measured **once**, with the real search model, and is shown as it came out.

| | Set B: StrataDB | Set C: StrataDB (current rules) | Similarity of meaning only (0.95 or higher), set B / set C |
|---|---|---|---|
| Returned an old answer to a question that needs another one (**error**) | **1 of 330 (0.3%)** | **1 of 330 (0.3%)** | 126 of 330 (38%) / 146 of 330 (44%) |
| Recognised a reworded question by itself | 33 of 220 (15%) | **66 of 220 (30%)** | 117 of 220 (53%) / 119 of 220 (54%) |
| Asked the person "Are you asking the same thing?" about a reworded question | 54 of 220 (25%) | 39 of 220 (18%) | not applicable |
| Asked the same about a look-alike | 67 of 330 (20%) | 81 of 330 (25%) | not applicable |

- The rules were first written without any of these questions and tuned with a set A. After set B, its one error was repaired ("we never ordered it" and "we ordered it but never got it") and the rules were made to recognise more, with A and B as tuning material. Then the finished rules were measured with set C.
- The one error of set C is still in the program: "Translate into French: The goods will be delivered on Tuesday." got the old answer to "... The goods were delivered on Tuesday." **Put a text that is to be translated or changed in quotation marks: then it is compared word for word.** Without them, small words such as "will" and "were" are not compared.
- Most freely reworded questions go to the AI once more. This costs money, but no wrong old answer is returned. **The very same question is always found.**
- When only a few words differ, the person decides. The words that differ are marked in colour, but if the person decides wrongly, the old answer is shown.
- On all pairs written so far, 1,390 look-alikes in English, the current rules return no wrong answer except this one. **That was checked after seeing them, so it does not show how well it works on new questions.**
- Japanese and Chinese have rules of their own. They were measured on 27 December 2026 with 460 look-alikes: 2 errors of 320 in Japanese, 0 of 140 in Chinese. Afterwards the 2 errors were repaired, and a large list of Japanese synonyms was taken out, because it hardly helped: with or without it, 60 of the 240 Japanese rewordings of that set are recognised.

The questions are in `tests/pairs`. You can repeat the measurement with `python apps/13-stratadb/scripts/quality.py --vectors`.

**2. Speed** (GitHub's standard Linux machine: 4 threads, 15.3 GB of memory, no GPU)

| | |
|---|---|
| A new question, answered by Qwen3.5 4B from the documents (English, three runs; the first one includes starting the AI) | first 9.8 to 12.9 s, others 3.4 to 9.5 s |
| The same question again, also reworded | 0.1 to 0.5 s |
| Finding near ones among 10,000 vectors (measured on 27 December 2026 on a cloud PC with 4 cores) | Rust 1.2 ms, Python fallback 47 ms |

**3. Money saved**: about £5 in the sample month (370 made-up uses). One question costs around one penny. **For a company with a few hundred short questions a month, the saving is not large.** It helps when the AI reads long documents, and when there are many questions.

## Running it

Windows: extract the zip and double-click `Start_StrataDB.bat`.

From source (in the top folder of the repository):

```bash
pip install -e packages/ai-core -e apps/13-stratadb
```

```bash
python -m stratadb
```

The browser opens `http://127.0.0.1:8777/`. A sample of a fictional British company, Brackenmoor Trading, is included.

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

- **Two questions are compared by rules, not by an AI.** An English question is taken apart (`stratadb/english.py`): "last month" becomes a month of the calendar, "two weeks" becomes 14 days, "How much may I spend on a hotel" becomes "limit, hotel". About 250 lines written for this program say which words mean the same in an office (`stratadb/english_words.py`). Every part has to agree. Japanese and Chinese have rules of their own (`stratadb/japanese_chinese.py`).
- **The memory is its own database, written in Rust.** The storage part (LSM tree, write-ahead log, detection of damage and recovery, keys with an expiry time) comes from my earlier work [StrataDB](https://github.com/yirenqiao/1219). The following was added.
  - Support for Windows (the original ran only on Linux)
  - Vector search
  - An interface for calls from Python (9 C functions. `unsafe` is used only in this one file)
  - The answer, the index and the vector are written in **one atomic batch**. Even if the power fails in the middle, it never happens that only one of them remains.
- **It also works on a PC without the engine.** It switches to a fallback that uses SQLite from the Python standard library, and says so on the screen. If you add the engine later, it takes over the remembered answers.
- **How the saving is calculated**: (input tokens × input price + output tokens × output price) ÷ 1,000,000 × exchange rate. Only answers that a commercial API made count, each time they are used again. Answers of the in-house model count as 0, and uses after which "Do not use this, ask again" was pressed are taken out. The prices were checked on the official page of each company on 27 December 2026. The sample data uses two invented models, "large-model" ($4 / $20 per million tokens) and "small-model" ($2 / $10). The amounts are shown in the currency of the settings, in pounds at first. The exchange rate (£0.75 per dollar) is only an assumption, and you can change it on the screen.

### Connecting other software

LocalMind, HelpDesk AI, ShiruBase, MacroRescue and AnswerLantern can use this memory too. **All of them are off at first.** Only the apps that you switch on under "Connect and prices" use it. When you stop StrataDB, they work as before.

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
- About 3,400 pairs of look-alike questions do not get each other's answer (with the one known exception above), and the rules do not recognise fewer rewordings than before.
- No old answer is returned after a document was edited or a new document was added.
- A person or an app without permission gets no answer, and is not told that one exists.
- The amounts of money follow the formula.
- The two storage engines behave the same.
- Nothing is damaged when writing stops in the middle.
- The sample works as described in all three languages, whatever day you start it.
- Every operation on the screens (PC and smartphone sizes).

The 74 tests of the engine passed on Linux and on a real Windows (GitHub Actions, with a fifth of the random steps) on 28 December 2026.

## What it cannot do

- **Errors do not go down to 0.** For new English questions, it returned an old answer to 0.3% of the questions that needed a different one. Check the source and the date before an important decision.
- Many questions that are worded very differently are not recognised as the same. It is mainly short rewordings that work.
- The questions in the measurement were written by generative AI. **It has not been tried with the questions of a real company yet.**
- It does not remember questions that continue a conversation ("And that one?").
- The amount saved is an estimate. The connection to commercial APIs has not been tested with a paid key. Discounts such as prompt caching are not included in the calculation.
- There is no login. "Ask as" is only a choice on the screen, and nobody checks who you are. It is made for use on one PC.
- Remembered answers are not encrypted. They are saved in the folder of the PC user, with permissions that let only that user read them.
- The Redis-compatible server of the original StrataDB is not included.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published. Its screens were only operated with Wine on Linux, before the last changes.
- Windows has no command that forces a change of a folder to disk (fsync on a directory), so this part is left to the Windows file system.

## Sources and licence

- Japanese text is split into words with [SudachiPy](https://github.com/WorksApplications/SudachiPy) and [SudachiDict](https://github.com/WorksApplications/SudachiDict) (Apache-2.0). The lists of synonyms, English and Japanese, are written for this program.
- The model for search by meaning is EmbeddingGemma 2 (Apache-2.0). It is downloaded only when the user presses the button.
- Sources of the prices: [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing), [OpenAI](https://developers.openai.com/api/docs/pricing), [Google](https://aistudio.google.com/docs/pricing) (checked on 2026-12-27).
- The code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
