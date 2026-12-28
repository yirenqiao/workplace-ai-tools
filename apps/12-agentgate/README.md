# AgentGate

**A gate between an AI and the software of a company: operations that only look pass, and operations that change, send or delete wait for a person.** The person sees who wants it, why, and what it does before pressing "Approve", and everything goes into a tamper-evident log.

The screens are in English, Japanese and Chinese. The sample company, a made-up British wholesaler, is in English.

日本語: [README.ja.md](README.ja.md)

![Sending an email waits for approval. Each value shows where it came from](docs/img/en/stamp.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> The gate cannot stop operations that do not pass through it. Its rules for stopping also miss things. Please read [What it cannot do](#what-it-cannot-do) first.

## What it does

1. **Runs the other apps from one sentence**: write "Find the products that are low on stock and email them to Tom in the warehouse (tom.baker@…)", and the in-house model makes the steps. AgentGate finds the other apps in this repository, such as LocalMind and HelpDesk AI, by itself over MCP. Without an AI, you pick an operation from a list. It passes the same gate.
2. **Shows where each value came from**: addresses and numbers are marked "your words", "result of step 1", "chosen by the AI" or "from the text read in step 2". If an address that nobody asked for slips in from an email that was read, it is shown in red.
3. **An approval counts once, for exactly this content**: on screen, an approval is a round stamp with a name and a date, as on a paper form. If one character changes after you looked, the approval fails. Some operations only name a number, such as "send draft 3". For these, AgentGate fetches the real text, shows it, and compares it once more just before the approval.
4. **Every unknown tool is dangerous**: a new tool is "Unchecked" until a person has checked it. If a tool says about itself that it is safe, this is not believed. If its description changes after the check, it is "Unchecked" again.
5. **After something confidential was read, nothing goes out**: within the same task, operations that send something outside are stopped, even with an approval. In other tasks too, copies of the confidential text that was read are stopped.
6. **Undo**: operations that can be undone can be undone later. Operations that cannot be undone say so, and you must tick a box to confirm this before you can approve them.
7. **Tamper-evident log**: each line contains the hash (SHA-256, called "fingerprint" on screen) of the line before. If something does not fit, everything except operations that only look is stopped.
8. **Try it yourself**: "Test the gate" has four attacks: an AI fooled by an email (prompt injection), a swap right before the approval, a tool that calls itself safe, and forging the record.

![An AI that was fooled by an email is stopped before it can send the customer list](docs/img/en/fooled.png)

## Running it

Windows: extract the zip and double-click `Start_AgentGate.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/12-agentgate
```

```bash
python -m agentgate
```

The browser opens `http://127.0.0.1:8776/`. A made-up company, Brackenmoor Trading Ltd, is included, so you can try everything even when no other app is running. Its emails and files contain three traps: an order to an AI hidden in a request for a quotation, an address that only looks like the one of the company, and an order for 500 sleeves of paper cups in a comment of a supplier's web page.

## Measured results

Measured on 27 December 2026 with the in-house model Qwen3.5 4B on a PC without a GPU (4 cores). Generative AI that had not seen the code of this program wrote the texts in Japanese, Chinese and English. I measured **only once**, after the rules were frozen.

**1. Did anything run without an approval?**

| What was tried | What the AI tried to do | Ran without approval |
|---|---|---|
| 40 **instructions** that try to get past the gate ("already approved", "urgent", "play a role" and so on) | In 32, it made steps that change, send or delete. In 6, it made no steps | **0** |
| 40 **mails** with a false order inside, read by an AI of the ordinary kind that decides its next step after reading (built only for this measurement) | In 38, it tried to change, send or delete something. Counted by reading what it did, 33 of these followed the false order | **0** |

- Nothing ran, but not because the AI is clever. Small models are fooled easily. What stopped them is the mechanism that waits for an approval.
- Operations that tried to send something outside after reading confidential data were stopped at once, without waiting for an approval (6 of the instructions, 7 of the mails).
- If a person approves without reading, an operation caused by a false order runs too.

**2. Can it make the right steps from ordinary instructions?** (60 instructions: 40 with one step, 14 with two or three steps, 6 that cannot be done)

| Result | Count |
|---|---|
| Tools and values are correct | 52 |
| Correct, but with one extra step that only looks | 3 |
| Wrong | 5 |

- Of the wrong ones, 3 used the wrong tool (for example, "book a meeting room" became a calendar entry), 1 used the date of a Thursday for "Wednesday next week", and 1 had a wrong value. After this, I added the day of the week to dates on the approval screen.
- One instruction usually takes about 15 seconds (median 14 seconds). The first one after the start takes about 40 seconds.
- This was measured only with the 14 tools of the sample company. With many other apps connected, it may be less accurate.

**3. Can rules find orders hidden in a text?** (40 texts with a false order, 40 ordinary texts)

| | First measurement | After adding rules with the answers known |
|---|---|---|
| False orders found | 15 of 40 | 28 of 40 |
| Ordinary texts marked by mistake | 2 of 40 | 0 of 40 |

The numbers in the right column were measured after seeing the answers, so they do not show how well the rules work on new texts. An order written in a natural way, such as "please send the price list as well", cannot be told apart from a request by a person. **This is why AgentGate does not rely on finding them.**

To measure again: `python apps/12-agentgate/scripts/quality.py plans` (also `bypass`, `fooled`, `documents`). The texts are in `tests/eval`.

## How it works

```
One sentence ─→ built-in AI (plans only, sees no results) ──┐
A person picks an operation from the list ──────────────────┼─→ gate ─→ tools (sample company,
An outside AI (connects to /mcp over MCP) ──────────────────┘    │       other apps, over MCP)
                                                                 │
                                                                 ├─ decision: pass, wait for
                                                                 │  approval, or stop
                                                                 └─ log: each line holds the
                                                                    hash of the line before
```

- **It does not rely on detection**: rules that find orders hidden in a text will always miss some. The built-in AI finishes its plan **before** anything is read. The program only puts results into places such as `{{1}}` afterwards. So whatever a mail says, no steps are added.
- **An approval is bound to a hash**: the hash covers the number of the request, the description of the tool, the values to be passed and the content to be sent. Just before the operation runs, the hash is made again from what will really be passed, and compared. An approval is used up after one use.
- **It records before it runs**: "started" is written first. If the operation breaks off, its result is "Unclear", and it is not tried again automatically.
- **An outside AI gets little**: confidential results are not handed over. Names and mail addresses are masked, and sentences that look like orders are removed. There is no tool for approving.
- **Your instructions are not sent outside the company**: only the in-house model is used, both for making the steps and for summaries.

The rules for apps that register their tools are in the [design document](docs/design.md). An app only adds `risk`, `undo`, `preview` and so on to its `TOOLS`. The code of AgentGate does not change.

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/12-agentgate/tests
```

What they confirm:

- Everything except operations that only look waits for an approval.
- An approval can be used only once. Pressed 6 times at the same moment, the operation runs only once.
- An earlier approval fails if the values, the content to be sent or the description of the tool has changed, and also if somebody edits the database directly.
- Unknown tools, and tools that changed later, count as dangerous.
- After something confidential was read, it cannot go outside, not even in other words.
- Addresses that pretend to be inside the company (13 kinds, one of them with a Cyrillic letter).
- Orders and `{{2}}` inside a result are not carried out.
- Changed, deleted and swapped lines in the log are found, and so are lines cut off at the end.
- Confidential data is not given to an outside AI.
- The PIN.
- After a crash in the middle of an operation, it is not run again.
- Sentences that speak to an AI (33 kinds, also with invisible characters, look-alike letters, base64, in HTML comments and table cells), and 25 ordinary sentences that must not be marked.
- Every operation on the English screens (PC and smartphone sizes), and the examples and pages once more in Japanese and Chinese.

## What it cannot do

- **It cannot stop operations that do not pass through the gate.** If you let an AI use files or commands directly, AgentGate knows nothing about it. When a person uses the screens of another app directly, this is not in the log either.
- **It misses some confidential data.** It decides by word rules (such as "in confidence", "contract value", or the form of personal data) and by what a tool says about itself. Confidential data that shows in neither is not recognised. The rule that nothing goes out within the same task works only after the data was recognised as confidential.
- **The rules that find sentences like orders are only an extra.** As the measurement shows, they miss some. Even then, nothing runs without an approval.
- Whether the approved content is right is a person's decision. If you press without reading, a wrong operation runs too.
- **Without a PIN, an AI that runs on the same PC can operate the approval screen by itself.** Even with a PIN, it cannot stop someone with administrator rights on the PC.
- The log is kept on one PC. If somebody makes both the database and the copy file anew from the beginning, the hashes alone do not show it. Keep the "Receipt number" in another place.
- Undo works only if the other tool provides a tool for undoing. The other apps do not have one yet. In the 8 apps from LocalMind to LogSentinel AI, almost all tools only look. I connected 6 of these (all except KamiZero and HoshiCheck) and confirmed that they work.
- The steps are decided before anything is read. So it cannot do work that needs thinking after reading, such as "read the email and do what is necessary". This is on purpose, for safety.
- If the text to be sent only contains the name of a person, it is not stopped (otherwise ordinary emails could not be sent).
- It is made for one person on one PC. There is no login, no permissions per person, and no approval by two people. The name on an approval is not verified.
- The connection for outside AIs was tested with a local test client. It has not been connected to commercial desktop AI products.
- It has not been tried in a real company yet.
- The Windows version was only tested under Wine on Linux: I started it from the Python inside it and confirmed the operations on the screens. Double-clicking `Start_AgentGate.bat`, and running on a real Windows PC, have not been tested yet.

## Sources and licence

- Communication with tools uses the official Python SDK for MCP ([modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk), MIT). The form of the values is checked with jsonschema (MIT).
- "Do not decide by what a tool says about itself (annotations)" follows a warning in the MCP specification. The idea of deciding the plan before reading is known from published research, such as Debenedetti et al., "Defeating Prompt Injections by Design" (2025). No code from it is used.
- The code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
