# ai-core

The AI parts that all applications share. It also runs on its own.

- Checks the hardware and picks one model that is good enough for Japanese office work and answers faster than a person reads (`recommend.py`)
- Downloads models and llama.cpp so that a broken download continues where it stopped, and compares the SHA-256 (`download.py`)
- Runs models larger than the memory by reading them from the SSD (`runtime.py`, "slow and careful" mode)
- Judges how sensitive a text is and decides between the local model and a commercial API. There is one way out of the company: `gateway.py`
- Treats a text with personal data as "confidential" and does not send it (`pii.py`, `sensitivity.py`)
- Writes an answer with sources from passages (`answer.py`). It checks the sources, numbers, quotes and content of the sentences, and does not show an answer that the sources do not support (`verify.py`)
- Finds passages by meaning, not only by words (`embed.py`). A small model (0.3 GB) runs next to the answering model with half of the cores and low priority
- Reads Word, Excel, PDF, CSV and text (`files.py`). Numbers that Word adds by itself, such as "Article 3", are turned back into text
- Turns "last December" or "the first half of this fiscal year" in a question into dates (`periods.py`)
- The common screens, texts and start-up of every application (`webapp.py`, `packages/ui`)
- Measures the accuracy and speed of a model with 10 office tasks (`healthcheck.py`)
- An OpenAI-compatible interface (`/v1/chat/completions`) and a usage log that does not store texts

```bash
pip install -e packages/ai-core
python -m ai_core detect     # show the hardware and the recommended model
python -m ai_core serve      # start only the OpenAI-compatible interface, for other software
pytest packages/ai-core/tests
```

## What it cannot do

- Personal data is found by rules. Rare surnames, foreign names and indirect wording can be missed.
- The check of numbers only tells whether a number is in the documents. If the model picks another number from the same documents, the check does not notice.
- The check of sentences compares words, so it works only when both the answer and the documents are in Japanese.
- A negation such as "you cannot" or "it is not necessary" is stopped only when the documents contain no negation and no limit at all.
- The commercial APIs (Anthropic, OpenAI, Gemini) were tested with a fake server that records the traffic. They have not been checked with a paid key.
