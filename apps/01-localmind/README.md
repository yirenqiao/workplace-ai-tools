# LocalMind

**Ask your company's files on your own PC.** You ask questions about company documents in plain words, and every answer names its sources. The documents stay inside the company.

The interface is in English, Japanese and Chinese. The sample documents are in English and belong to an invented British wholesaler, Brackenmoor Trading Ltd.

日本語: [README.ja.md](README.ja.md)

![Morning report with contradictions between documents and wrong totals](docs/img/en/report.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF: [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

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

Measured on 22 December 2026 on a cloud PC without a GPU (Xeon 2.3 GHz, 4 cores, 15.7 GB of memory).

| Use | Model | Result |
|---|---|---|
| Questions during the day | Qwen3.5 4B (2.7 GB) | 10 of 10 office tasks correct, 7.5 tokens per second, about 8 seconds to answer a sample question |
| Night analysis | Gemma 4 26B (16.9 GB, larger than the memory) | 6 documents analysed in 7 minutes 25 seconds. It found both planted contradictions and the one planted wrong total |

The sample documents are short. Real documents take longer.

You can measure the accuracy of the daytime answers with `python apps/01-localmind/scripts/quality.py`. It asks 8 questions about the sample documents, and all 8 answers were correct (Qwen3.5 4B). The questions are self-made and few, so this is only a rough guide.

## How it works

```
Browser ── localmind (FastAPI, 127.0.0.1 only)
             ├─ document search (SQLite, BM25)
             ├─ night analysis (totals and due dates: program;
             │                  contradictions: model, then checked against the original text)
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
- It looks for contradictions only in the 8 most similar pairs of passages.
- There is no login or permission management. One person uses it on one PC.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version was only checked with Wine on Linux. It still has to be checked on real Windows, on a PC with a GPU and with a paid commercial API.
