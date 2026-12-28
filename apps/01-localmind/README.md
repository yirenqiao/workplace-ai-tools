# LocalMind

**Ask your company's files on your own PC.** You ask questions about company documents in plain words, and every answer names its sources. The documents stay inside the company.

The interface is in English, Japanese and Chinese. The sample documents are in English and belong to an invented British wholesaler, Brackenmoor Trading Ltd.

![Morning report with contradictions between documents and wrong totals](docs/img/en/report.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#localmind"><img src="docs/intro.en.png" width="440" alt="Video: LocalMind in 48 seconds"></a>

Video: [LocalMind in 48 seconds](https://yirenqiao.github.io/workplace-ai-tools/#localmind), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

## What it does

1. **Ask your documents**: Add Word, Excel, PDF, CSV or text files and ask questions. A program checks whether the numbers and the sentences of the answer are in the documents. If the documents do not contain the answer, the app says "Not found".
2. **Night analysis**: During the day, a small model answers quickly. At night, a large model that does not fit in memory reads the documents with the help of the SSD. In the morning you get a report on contradictions between documents, wrong totals and overdue tasks. The report is written in the language of the screen.
3. **Model check**: The app suggests one model that fits your PC. It then measures accuracy and speed with 10 office tasks, in English (in Japanese when the screen is Japanese).
4. **Split by sensitivity**: Even if you allow a commercial API, confidential documents and personal data are processed only by the in-house model. Each answer shows where it was processed and why.

## Running it

Windows: extract the zip and double-click `Start_LocalMind.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/01-localmind
python -m localmind
```

Your browser opens `http://127.0.0.1:8765/`. Sample documents are included, so you can try it at once.

## Measured results

Measured on 28 December 2026 with Qwen3.5 4B (2.7 GB) on GitHub's standard Linux machine: 4 threads, 15.3 GB of memory, no GPU. The material was written with generative AI by a separate writer who had not seen the program or its rules. Set A was used to improve the program. Set B was run once, after the program was final.

| What | Set A | Set B |
|---|---|---|
| Questions about the sample documents answered rightly | 29 of 30 | **27 of 30** |
| ... of these, "Not found" when no document has the answer | 7 of 8 | **7 of 8** |
| Contradictions found between the documents of a small company (6 files) | 1 of 4 | **4 of 4** |
| ... pairs reported that are no contradiction | 1 | **2** |
| Totals in tables judged rightly (no AI) | 10 of 10 | **10 of 10** |
| Tasks with a deadline, right date and state (no AI) | 14 of 14 | **9 of 14** |

- An answer took 6 to 14 seconds on average, depending on the machine. The night analysis of the six sample documents took 5 minutes 31 seconds. It found both planted contradictions, the wrong total and the overdue task, and reported two more pairs that are no contradictions.
- In set B, two wrong answers passed the check of numbers and sentences. In one, the program took "leave the company" for "leave on a trip".
- In set A, two of the four contradictions were not among the 8 pairs of passages that are compared.
- After set B, the rule for tasks was extended: the five missed ones stood in running text or were checkboxes with only a date. On two new companies (set C, 10 files, run once), 34 of 42 tasks had the right date and state, 5 lines were listed that are no tasks, and 18 of 20 totals were judged rightly. Four of the eight wrong ones were tasks whose text says "done" in other words ("they all went off in time"): they were listed as overdue. Three were not found. Three faults seen there were corrected afterwards (a list of expenses read as tasks, bold text read as a list item, "All together" not read as a total). That state is not measured on new documents.
- The ten office tasks of the model check: 10 of 10 right, 7 tokens per second (cloud PC, 4 cores, 15.7 GB of memory, no GPU).
- Not measured with English documents: the night analysis with a large model that does not fit in memory.

The material is in `tests/quality`. To run it yourself:

```bash
python apps/01-localmind/scripts/quality.py questions B
python apps/01-localmind/scripts/quality.py company B model
```

## How it works

```
Browser ── localmind (FastAPI, 127.0.0.1 only)
             ├─ document search (SQLite, BM25)
             ├─ night analysis (totals and due dates: program;
             │                  contradictions: model, its quotes checked against the original text)
             └─ ai-core ─ sensitivity check ─┬─ in-house: llama.cpp
                                             └─ outside: commercial API (only if you choose it)
```

Other software can use it through an OpenAI-compatible interface (`/v1`) and through MCP (`/mcp`). Confidential documents are not offered through MCP.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/01-localmind/tests
```

The tests check that:

- personal data never leaves the company, whatever the settings are (a fake API server records the traffic)
- deadlines and totals are read in the ways people write them ("by 5 pm on Friday 8 January", "due 10 December, extended to 7 January", brackets for a minus)
- the app does not stop when there is no network, no model, not enough space or a wrong API key
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- The check of whole sentences compares words, so it works only when the answer and the documents are in the same language, English or Japanese. Otherwise the program checks the source numbers and the figures, but not the sentences.
- Without a model, a question in another language than the documents finds nothing.
- Answers are not always right. The number check only tells whether a number is in the documents. If the documents contain two numbers and the model picks the wrong one, the check does not notice.
- Personal data and confidentiality are judged by fixed rules, and the rules can miss something. If a document must not leave the company, set it to "Confidential" by hand.
- It cannot read scanned PDFs, pictures or handwriting.
- It looks for contradictions only in the 8 most similar pairs of passages, and the small model also reports pairs that do not contradict each other. Read both sentences before you change a document.
- It reads a deadline only if it is a calendar date. "By Friday" is not listed. If a text says in unusual words that a task is done, the task is still shown as overdue.
- There is no login or permission management. One person uses it on one PC.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux. It still has to be checked on a PC with a GPU and with a paid commercial API.
