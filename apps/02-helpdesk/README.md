# HelpDesk AI

**An internal help desk that gets fewer inquiries the more it answers.** When the manuals do not cover a problem, the staff reply, and that reply becomes the next manual.

The interface is in English, Japanese and Chinese. The sample manuals and inquiries are Japanese.

日本語: [README.ja.md](README.ja.md)

![The page "Fewer inquiries" with the share of inquiries solved without the staff (fictional sample data)](docs/img/en/insight.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF: [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **Answers from the manuals**: Describe a problem and you get steps based on the manuals, with sources. A program checks the source numbers, the figures and the sentences of the answer against the manuals. If the manuals do not cover the problem, the app does not answer. It sends the inquiry to the staff.
2. **A reply becomes the next manual**: The app drafts a manual from the reply of the staff. It hides names first, and it points out anything that is not in the original reply. A person checks and publishes the draft. From then on, the same inquiry is answered automatically. Questions that keep coming without a manual are listed, most frequent first.
3. **In an emergency, AI does not answer**: For a lost device, a suspicious mail, a mail sent to the wrong person and similar cases, the app shows at once whom to call and what to do. People wrote these texts. The staff also see the emergency on their screen. There are two checks: fixed rules and the in-house model. The model can never overrule the rules.
4. **Shows uneven workload**: You see whether one person writes most of the replies, and which manuals do not help.

## Running it

Windows: extract the zip and double-click `Start_HelpDeskAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/02-helpdesk
python -m helpdesk
```

Your browser opens `http://127.0.0.1:8766/`. Eight weeks of inquiries at a fictional company are included, so you can try it at once.

## Measured results

Measured on 22 December 2026 with Qwen3.5 4B (2.7 GB) on a cloud PC without a GPU (Xeon 2.3 GHz, 4 cores, 15.7 GB of memory). All test texts are fictional and were written by generative AI. Results in a real workplace will differ.

Recognising emergencies (30 urgent texts and 40 normal inquiries that were not used when the rules and the instructions for the model were adjusted):

| Method | Urgent texts found | Normal inquiries wrongly called urgent |
|---|---|---|
| Rules only (no AI) | 14 of 30 | 0 of 40 |
| Rules and model | 30 of 30 | 0 of 40 |

This table shows the second run. In the first run, 2 of the 40 normal inquiries were wrongly called urgent. Two examples were then added to the instructions for the model.

On the 70 texts that were used for the adjustment, rules and model found 30 of 30 urgent texts and wrongly called 2 of 40 normal inquiries urgent. Sorting into 6 categories was right for 36 of the 40 normal inquiries that were not used for the adjustment.

Of 12 inquiries about the sample manuals, 10 gave the expected result. One normal inquiry was shown as an emergency. One inquiry went to the staff because the app did not find the answer, although it is in the manuals. One inquiry takes 2 to 35 seconds. While you wait, the app shows the closest manual as it is.

## How it works

```
Employee ─ inquiry ─ emergency? ─── emergency? ─── search the ─── model ───── program checks
                     (rules)        (model)        manuals        answers     the answer
                        │              │                                          │
                        └───── yes ────┴─ show the contact                    not solved
                                                                                  │
manual ←─ a person publishes it ←─ draft (model) + check (program) ←─ reply ←─── staff
```

- The search uses BM25 (it compares words). The words of the people who asked are added to the index of each manual. So the more the app is used, the more different wordings lead to the right manual.
- The handling of inquiry states, and the protection against overwriting when two people change something at the same time, come from the earlier project TeamDesk ([1219](https://github.com/yirenqiao/1219)). The design was rewritten in Python.
- Other software can use MCP (`/mcp`) to search the manuals, see the number of inquiries and send in an inquiry. The texts and names of inquiries are not given out.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/02-helpdesk/tests
python apps/02-helpdesk/scripts/quality.py     # 12 inquiries to the installed model, graded by code
```

The tests check that:

- no model reads an emergency inquiry (when the rules recognised it)
- personal data does not leave the company
- names do not get into a manual
- changes made on two screens at the same time do not overwrite each other
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- The check of whole sentences compares words, so it works only when the answer and the manuals are both in Japanese. With an answer in English or Chinese, the program checks the source numbers and the figures, but not the sentences.
- It does not recognise every emergency. Without AI, it misses about half of them. In an urgent case, call first. The screen always shows the phone number.
- There is no login or permission management. This version is for trying it on one PC. For use in a company, it needs employee sign-in and permissions for each department.
- The staff are told on the screen only. The app does not send mail or chat messages.
- The check only tells whether the words and numbers are in the manual. It does not notice a wrong meaning.
- The manual search compares words. If the wording is very different, it may not find the manual. The inquiry then goes to the staff.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version was only checked with Wine on Linux. It still has to be checked on real Windows and on a PC with a GPU.
