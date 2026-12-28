# HelpDesk AI

**An internal help desk that gets fewer questions the more it answers.** When the manuals do not cover a problem, the people of the help desk reply, and that reply becomes the next manual.

The interface is in English, Japanese and Chinese. The sample is a made-up British firm, Brackenmoor Trading Ltd: its manuals and questions are in English, and the emergency advice fits the United Kingdom.

![The page "Fewer questions" with the share of questions solved without the help desk (made-up sample data)](docs/img/en/insight.png)

<a href="docs/intro.en.mp4"><img src="docs/intro.en.png" width="440" alt="Video: HelpDesk AI in 52 seconds"></a>

Video: [HelpDesk AI in 52 seconds](docs/intro.en.mp4), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md) (PDF in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

## What it does

1. **Answers from the manuals**: Describe a problem and you get steps based on the manuals, with sources. A program checks the source numbers, the figures and the sentences of the answer against the manuals. If the manuals do not cover the problem, the app does not answer. It sends the question to the help desk.
2. **A reply becomes the next manual**: The app drafts a manual from the reply of the help desk. It hides names and passwords first, and it points out anything that is not in the original reply. A person checks and publishes the draft. From then on, the same question is answered automatically. Questions that keep coming without a manual are listed, most frequent first.
3. **In an emergency, AI does not answer**: A lost laptop, a strange link that was clicked, a ransom note, a customer list sent to the wrong person, changed bank details, smoke from a power supply, a stranger in the server room and similar cases: the app shows at once whom to call and what to do. People wrote these texts. The help desk also sees the emergency on its screen, with what comes after the call (reporting phishing and fraud, the 72 hours for the Information Commission). There are two checks: fixed rules and the in-house model. The model can never overrule the rules.
4. **Shows uneven workload**: You see whether one person writes most of the replies, which manuals do not help, and which ones nobody has checked for half a year.

## Running it

Windows: extract the zip and double-click `Start_HelpDeskAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/02-helpdesk
python -m helpdesk
```

Your browser opens `http://127.0.0.1:8766/`. Eight weeks of questions at the made-up company are included, so you can try it at once.

## Measured results

Measured on 28 December 2026 with Qwen3.5 4B (2.7 GB) on GitHub's standard Linux machine without a GPU (4 threads, 15.3 GB of memory). All test messages are made up and were written by generative AI, by a writer that saw only a description of the task and the eight sample manuals, not the program. It wrote two sets. Set A, and 287 messages of our own, were used to adjust the rules and the instructions for the model. Nothing was adjusted to set B. It was run a second time when the parts that this program shares with the others had changed; the numbers below are from this second run. The first run gave the same numbers, except for the sorting (42 of 45). Results in a real workplace will differ.

Recognising emergencies, set B (45 emergencies of nine kinds and 45 ordinary messages):

| Method | Emergencies found | With the right card | Ordinary messages wrongly called an emergency |
|---|---|---|---|
| Rules only (no AI) | 23 of 45 | 20 of 45 | 1 of 45 |
| Rules and model | 41 of 45 | 37 of 45 | 2 of 45 |

The set is hard on purpose. By the writer's own count, 2 of 5 messages of each kind play the danger down or do not notice it ("The new standing desk … gives you a little tickle in the fingers when you touch the frame"), and at least 18 ordinary messages sound like an emergency. The four that were missed all play it down. The two false alarms were a tablet that had turned up again and a sandwich order sent to the wrong Steve.

Before anything was adjusted, the rules alone found 35 of 45 emergencies in set A and wrongly called 3 of 45 ordinary messages an emergency. After the adjustment they found all 45, with no false alarm. The much lower result in set B shows how far such rules carry over to wordings that nobody has seen before.

Sorting into 6 categories was right for 41 of the 45 ordinary messages of set B.

Of 14 questions in set B (10 that a sample manual answers, 4 that none answers), 11 gave the expected result. Two went to the help desk although the answer is in a manual, and one was shown as an emergency ("her broadband is off"). In set A it was 13 of 14. An answer took 6 to 39 seconds. While you wait, the app shows the closest manual as it is, when one is close enough.

Not measured: messages in Japanese and Chinese with the new instructions, and the quality of drafts.

## How it works

```
Staff ── question ── emergency? ─── emergency? ─── search the ─── model ───── program checks
                     (rules)        (model)        manuals        answers     the answer
                        │              │                                          │
                        └───── yes ────┴─ show the contact                    not solved
                                                                                  │
manual ←─ a person publishes it ←─ draft (model) + check (program) ←─ reply ←─ help desk
```

- The rules (`helpdesk/urgent.py`) look for groups of words that occur together in any order, and for words that turn the meaning round: training, something found again, a figure of speech, "only mine". Japanese and Chinese have rules of their own.
- The search uses BM25 (it compares words, their stems and a small list of words with the same meaning). When few words of a question are in the manuals, the model on this PC adds other words for the same thing, and reads weaker finds as well. The words of the people who asked are added to the index of each manual. So the more the app is used, the more different wordings lead to the right manual.
- The handling of the states of a question, and the protection against overwriting when two people change something at the same time, come from the earlier project TeamDesk ([1219](https://github.com/yirenqiao/1219)). The design was rewritten in Python.
- Other software can use MCP (`/mcp`) to search the manuals, see the number of questions and send in a question. The texts and names of questions are not given out.

## Where the emergency advice comes from

The cards are written in our own words after public pages, read on 28 December 2026: National Cyber Security Centre ([lost devices](https://www.ncsc.gov.uk/guidance/end-user-devices-advice-end-users), [scam messages](https://www.ncsc.gov.uk/collection/phishing-scams/what-to-do), [ransomware](https://www.ncsc.gov.uk/section/respond-recover/sole-ransomware-attack), [hacked accounts](https://www.ncsc.gov.uk/section/respond-recover/hacked-accounts), [disrupted organisations](https://www.ncsc.gov.uk/sites/default/files/2026-07/NCSC-What-to-do-when-cyber-attacks-disrupt-your-organisation.pdf)), GOV.UK ([reporting scams](https://www.gov.uk/report-suspicious-emails-websites-phishing), [cyber incidents](https://www.gov.uk/report-cyber), [police](https://www.gov.uk/contact-police), [999](https://www.gov.uk/guidance/999-and-112-the-uks-national-emergency-numbers)), the Health and Safety Executive ([electricity](https://www.hse.gov.uk/electricity/faq.htm), [RIDDOR](https://www.hse.gov.uk/riddor/dangerous-occurences.htm)) and the UK GDPR ([Article 33](https://www.legislation.gov.uk/eur/2016/679/article/33), [Article 34](https://www.legislation.gov.uk/eur/2016/679/article/34)). Two names are new: Report Fraud replaced Action Fraud in December 2025, and the Information Commission took over from the Information Commissioner's Office on 30 September 2026.

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Steps that these pages do not name, such as leaving the building or not following a stranger, are our own. None of these bodies has checked or approved this program. The advice is general and fits the United Kingdom only; every company has to put in its own contacts and may change every text.

## Tests

```bash
pip install pytest playwright && playwright install chromium
pytest packages/ai-core/tests apps/02-helpdesk/tests
python apps/02-helpdesk/scripts/quality.py messages b      # the messages of the table above, with the installed model
python apps/02-helpdesk/scripts/quality.py questions b
```

The tests check that:

- no model reads an emergency (when the rules recognised it)
- personal data does not leave the company
- names and passwords do not get into a manual
- changes made on two screens at the same time do not overwrite each other
- the texts of all three languages are complete
- every operation on the screen works

## What it cannot do

- It does not recognise every emergency, above all when the writer does not notice the danger. Without AI, it misses about half of them (see the table). In an urgent case, call first. The screen always shows the phone number.
- The rules know the plain wordings of British English. The rules for Japanese and Chinese are simpler, and they were not measured with this version.
- There is no sign-in or permission management. This version is for trying it on one PC. For use in a company, it needs employee sign-in and permissions for each department.
- The help desk is told on the screen only. The app does not send mail or chat messages.
- The check only tells whether the words and numbers are in the manual. It does not notice a wrong meaning, and it does not notice when a manual is out of date.
- When an answer in Japanese or Chinese is based on English manuals, the program checks the source numbers and the figures, but not the sentences.
- The manual search compares words. If the wording is very different, it may not find the manual. The question then goes to the help desk.
- The automated tests, except the UI tests, also pass on real Windows (GitHub Actions). The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux. It still has to be checked on a PC with a GPU.
