# Software, models and materials used

Everything that was made for this repository is under Apache-2.0. The lists below were made, with the help of generative AI, from the LICENSE file of each item (checked on 2026-12-22; for InvoiceLantern on 2026-12-24).
There is no code under the GPL or AGPL and no code without a licence statement.

## From earlier work of the author

| Used in | From | What changed |
|---|---|---|
| `packages/ai-core/ai_core/textindex.py` | PaperLens (github.com/yirenqiao/1219, 03-ai-paperlens) | Took out the word splitting and BM25 and adapted them to company documents |
| `packages/ai-core/ai_core/pii.py` | A demo for medical offices | Extended to find names without a heading, addresses, old dates and mobile numbers |
| `apps/03-shirubase` (the idea of quoting by the number of the article) | PaperLens (as above) | Rewritten to quote articles instead of pages. Only `textindex.py` is used as code |
| `apps/04-insightdesk/insightdesk/values.py`, `tables.py` | InsightDesk (same repository, 06-data-insightdesk) | Rewritten, based on its way of reading values and running SQL read-only |
| `apps/07-answerlantern/answerlantern/lifecycle.csv` (the idea of a table with end-of-support dates) | A demo for medical offices | The dates were checked again on the pages of Microsoft; the table and the reading code are new |
| `apps/08-breachlantern/breachlantern/web.py` (rules for attack strings) and the part of `read.py` that reads web logs | LogSentinel (same repository, 01-security-logsentinel) | The rules were moved as they are; rules for forgotten files and for instructions to an AI were added. The judgement whether an attack got through, the reading of other logs and the reports are new |
| `apps/10-flowforge/flowforge/cron.py` (schedules), `static/diagram.js` (layout of the diagram), `flow.py` and `tokens.py` (the idea of checking flows and replacing words in names) | FlowForge (same repository, 04-platform-flowforge) | Moved from Go and JavaScript, with the end of the month and a vertical diagram. Running shell commands and HTTP were left out. Rehearsal, preview, approval and undo are new |
| `apps/11-pulsewatch/pulsewatch/check.py` (rules of the checks), `desk.py` (the idea of judging a stop, scheduled signals and totals per hour) | PulseWatch (same repository, 07-sre-pulsewatch, Java) | Rewritten in Python; it can send only GET. Finding changes, guessing the cause, past outages, reports and the sample shop are new |
| `apps/13-stratadb/engine` (storage engine, Rust) | StrataDB (same repository, 05-database-stratadb) | Only the storage part of the LSM tree was moved. The Redis-compatible server and the admin screen were left out; Windows support, vector search and a C interface were added |
| `apps/14-chartlantern/chartlantern/values.py`, `read.py` (rules for reading tables) | InsightDesk AI (`apps/04-insightdesk`) | Rewritten so that the cell of each value is kept. Writing the article and checking the numbers are new |

## Official material that is quoted

| Place | Source | Conditions |
|---|---|---|
| 45 outcomes in `apps/07-answerlantern/answerlantern/topics.json` (unchanged) | National Institute of Standards and Technology (2024) *The NIST Cybersecurity Framework (CSF) 2.0.* NIST CSWP 29. https://doi.org/10.6028/NIST.CSWP.29 | Republished courtesy of the National Institute of Standards and Technology. NIST does not endorse this software |

For the self-check of AnswerLantern, *Cyber Essentials: Requirements for IT Infrastructure* v3.3 of the UK National Cyber Security Centre was consulted, not quoted (UK Crown Copyright).

The end-of-support dates in `apps/07-answerlantern/answerlantern/lifecycle.csv` come from the product lifecycle pages of Microsoft Learn and were put into a table for this project (checked on 2026-12-24).

## Public information that was used as a source of facts

| Used in | Source | How |
|---|---|---|
| Emergency advice in `apps/02-helpdesk` | National Cyber Security Centre, GOV.UK, Health and Safety Executive, legislation.gov.uk (Open Government Licence v3.0, https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/ ) | Only facts were taken. The text was written for this project. The pages are listed in the README of the application |

## Used only for measuring (neither in the repository nor in the packages)

Used to measure the judgements of BreachLantern. No text or line from them was copied into the code, the samples or the documents.

| Name | Authors | Licence | Source |
|---|---|---|---|
| AIT Log Data Set V2.0 | Max Landauer, Florian Skopik, Maximilian Frank, Wolfgang Hotwagner, Markus Wurzenberger, Andreas Rauber (AIT Austrian Institute of Technology and others) | CC BY-NC-SA 4.0 | https://zenodo.org/records/5789064 |
| Public logs of SecRepo (web access logs, auth.log) | Mike Sconzo | CC BY 4.0 | https://www.secrepo.com/ |

## Run with Docker (neither in the repository nor in the packages)

Docker fetches these only when you start a scan in FlawLantern, and runs them in a separate network without a way outside. The LICENSE of each was checked before use (2026-12-27).

| Name | Purpose | Licence | Source |
|---|---|---|---|
| OWASP Juice Shop | Practice target | MIT | https://github.com/juice-shop/juice-shop |
| OWASP ZAP (zaproxy) | Scanner | Apache-2.0 | https://www.zaproxy.org/ |

The fictional ZAP reports used to measure the sorting of FlawLantern are in `apps/09-flawlantern/tests/reports/`. They were written by a generative AI that had not seen the program. They are not real records.

## Used at run time (not in the repository)

Downloaded from the publisher only when the user presses the button.

| Name | Version | Licence | Source |
|---|---|---|---|
| llama.cpp | b13604 | MIT (the libomp inside is Apache-2.0 WITH LLVM-exception) | https://github.com/ggml-org/llama.cpp |
| Qwen3.5 2B / 4B / 9B | - | Apache-2.0 | https://huggingface.co/Qwen (converted to GGUF by unsloth) |
| Qwen3.8 27B, Qwen4 35B-A3B | - | Apache-2.0 | https://huggingface.co/Qwen (as above) |
| Gemma 4 12B / 26B-A4B | - | Apache-2.0 | https://huggingface.co/google (as above) |
| EmbeddingGemma 2 (search by meaning, 0.3 GB) | - | Apache-2.0 | https://huggingface.co/google/embeddinggemma-2 (converted to GGUF by ggml-org) |

The exact source, revision and SHA-256 of each model are in `packages/ai-core/ai_core/model_catalog.json`.

InvoiceLantern reads characters with the models below. They are not in the repository. The zip for Windows contains them unchanged; when you run from source, they are downloaded when you press the button.

| Name | Licence | Source |
|---|---|---|
| PP-OCRv6 small (finding and reading characters, ONNX) | Apache-2.0 (Copyright PaddlePaddle Authors) | https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det_onnx and https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx |
| PP-LCNet_x1_0_doc_ori (direction of the paper, ONNX) | Apache-2.0 (as above) | https://huggingface.co/PaddlePaddle/PP-LCNet_x1_0_doc_ori_onnx |

The revisions and SHA-256 are in `apps/06-invoicelantern/invoicelantern/models.py`.

## JavaScript library (in the repository and in the packages)

| Name | Version | Licence | Place | Source |
|---|---|---|---|---|
| D3 | 7.9.0 | ISC (Copyright 2010-2023 Mike Bostock) | `apps/14-chartlantern/chartlantern/article/d3.min.js` (unchanged; the full text is next to it in `d3.LICENSE.txt`). It is also inside the HTML that ChartLantern writes, together with the full licence | https://github.com/d3/d3 |

## Python packages

`python scripts/third_party.py` writes this table again. The zip for Windows has the full texts in its folder `licenses`.
The Windows version also contains Python itself (PSF License), pywin32 (PSF License; unused parts such as the LGPL adodbapi were removed) and pywin32-ctypes (BSD-3-Clause).

Three licences in the Windows version of InvoiceLantern quote the GPL. Each was read and checked. No part is inside that falls under the conditions of the GPL.

- numpy: the GCC runtime library that comes with OpenBLAS. The GCC Runtime Library Exception leaves the licence of the program free.
- Pillow: for FreeType, the FreeType License was chosen, not the GPL (Portions of this software are copyright © The FreeType Project (www.freetype.org). All rights reserved.). Of xz, only liblzma (0BSD) is inside.
- pypdfium2: the text about the GCC runtime library is for the musl builds for Linux and does not concern the Windows version. The PDFium inside is under BSD-3-Clause and others.

The official builds of onnxruntime (MIT) are set to send usage data to Microsoft. InvoiceLantern turns this off by setting `ORT_DISABLE_TELEMETRY=1` before loading it.

sudachipy, used by StrataDB, has its LICENSE (Apache-2.0) in the official package. sudachidict-core (Apache-2.0) contains UniDic (BSD-3-Clause chosen) and a part of NEologd (Apache-2.0). The full text is in `apps/13-stratadb/stratadb/words/SudachiDict-LEGAL.txt`.
`stratadb.dll` in the Windows version of StrataDB contains the Rust standard library (MIT) and the start-up code of mingw-w64 (ZPL-2.1 and others). For the parts of the GCC runtime library (libgcc), the GCC Runtime Library Exception leaves the licence of the program free. The full text is in `apps/13-stratadb/engine/THIRD_PARTY.txt`.

<!-- python:begin -->
| Package | Version | Licence | Source |
|---|---|---|---|
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anthropic | 2.24.0 | MIT / Apache-2.0 | https://github.com/anthropics/anthropic-sdk-python |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| attrs | 26.1.0 | MIT | https://github.com/python-attrs/attrs |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| docstring_parser | 0.18.0 | MIT | https://github.com/rr-/docstring_parser |
| et_xmlfile | 2.0.0 | MIT / PSF-2.0 | https://foss.heptapod.net/openpyxl/et_xmlfile |
| fastapi | 0.168.4 | MIT | https://github.com/fastapi/fastapi |
| flatbuffers | 26.12.11 | Apache-2.0 | https://github.com/google/flatbuffers |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| httpcore | 1.0.9 | BSD-3-Clause | https://www.encode.io/httpcore/ |
| httpcore2 | 2.18.1 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| httpx | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx |
| httpx2 | 2.18.1 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| idna | 3.22 | BSD-3-Clause | https://github.com/kjd/idna |
| jaraco.classes | 3.4.0 | MIT | https://github.com/jaraco/jaraco.classes |
| jaraco.context | 6.1.2 | MIT | https://github.com/jaraco/jaraco.context |
| jaraco.functools | 4.6.0 | MIT | https://github.com/jaraco/jaraco.functools |
| jeepney | 0.9.0 | MIT | https://gitlab.com/takluyver/jeepney |
| jiter | 0.21.0 | MIT | https://pydantic.dev/docs/jiter/ |
| jsonschema | 4.26.0 | MIT | https://github.com/python-jsonschema/jsonschema |
| jsonschema-specifications | 2025.9.1 | MIT | https://github.com/python-jsonschema/jsonschema-specifications |
| keyring | 25.7.0 | MIT | https://github.com/jaraco/keyring |
| llmfit | 1.1.27 | MIT | https://github.com/AlexsJones/llmfit |
| mcp | 2.4.0 | MIT | https://modelcontextprotocol.io |
| mcp-types | 2.4.0 | MIT | https://modelcontextprotocol.io |
| more-itertools | 11.2.1 | MIT | https://github.com/more-itertools/more-itertools |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| olefile | 0.47 | BSD-3-Clause | https://www.decalage.info/python/olefileio |
| onnxruntime | 1.32.0 | MIT | https://onnxruntime.ai |
| openai | 3.74.1 | Apache-2.0 | https://github.com/openai/openai-python |
| openpyxl | 3.1.5 | MIT | https://foss.heptapod.net/openpyxl/openpyxl |
| opentelemetry-api | 1.46.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org |
| protobuf | 7.37.1 | BSD-3-Clause | https://developers.google.com/protocol-buffers/ |
| psutil | 7.2.2 | BSD-3-Clause | https://github.com/giampaolo/psutil |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| pydantic_core | 2.50.5 | MIT | https://github.com/pydantic |
| PyJWT | 2.15.1 | MIT | https://github.com/jpadilla/pyjwt |
| pypdf | 7.4.2 | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| pypdfium2 | 5.16.0 | MIT / Apache-2.0 / BSD-3-Clause | https://github.com/pypdfium2-team/pypdfium2 |
| python-multipart | 0.0.37 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| referencing | 0.37.0 | MIT | https://github.com/python-jsonschema/referencing |
| rpds-py | 2026.9.1 | MIT | https://github.com/crate-py/rpds |
| SecretStorage | 3.5.0 | BSD-3-Clause | https://github.com/mitya57/secretstorage |
| sniffio | 1.3.1 | MIT / Apache-2.0 | https://github.com/python-trio/sniffio |
| sse-starlette | 4.0.1 | BSD-3-Clause | https://github.com/sysid/sse-starlette |
| starlette | 1.11.2 | BSD-3-Clause | https://github.com/Kludex/starlette |
| SudachiDict-core | 20261015 | Apache-2.0 | https://github.com/WorksApplications/SudachiDict |
| SudachiPy | 0.7.0 | Apache-2.0 | https://github.com/WorksApplications/sudachi.rs |
| truststore | 0.10.5 | MIT | https://github.com/sethmlarson/truststore |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection |
| uvicorn | 0.58.0 | BSD-3-Clause | https://uvicorn.dev/ |
<!-- python:end -->

## Used only for development, manuals and videos (not in the packages)

| Name | Licence | Purpose |
|---|---|---|
| pytest, pytest-xdist | MIT | Tests |
| Playwright | Apache-2.0 | Automated UI tests, screenshots for the manuals and videos |
| HyperFrames | Apache-2.0 | Putting the videos together |
| FFmpeg | LGPL / GPL (used as a program) | Writing the videos |
| GSAP 3.15 | Standard "no charge" license (https://gsap.com/standard-license) | Motion in the videos. Not in the repository |
| VOICEVOX:九州そら | Terms of the voice library (https://zunko.jp/con_ongen_kiyaku.html ), used with credit | Japanese voice of the videos |
| Qwen3-TTS 0.6B CustomVoice, voice "Aiden" | Apache-2.0 | English voice of the videos. The voice is synthetic |
| Noto Sans JP / SC | SIL Open Font License 1.1 | Characters in the manuals and videos |
| uv | MIT / Apache-2.0 | Building the Windows version |
| XlsxWriter | BSD-2-Clause | Making the sample workbooks of MacroRescue |
| LibreOffice | MPL-2.0 (used as a program) | Recording the "results of the old version" in the samples of MacroRescue, checking how VBA behaves |
| oletools | BSD-2-Clause (neither in the repository nor in the packages, because some files and dependencies are under the GPL) | Checking the extracted macros |
| Wine | LGPL (used as a program) | Testing the Windows version |
| gitleaks | MIT | Looking for secrets before publishing |
