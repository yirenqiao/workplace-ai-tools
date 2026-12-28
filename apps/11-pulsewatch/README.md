# PulseWatch AI

**It notices that a system has stopped before its users do, and finds what changed before the stop.** When a web site or an internal system stops, it goes back in time through the changes before the stop (releases, settings, certificates, passwords, disk space, visitors and so on) and lists them, the most likely cause first, each with its evidence.

The interface, the outage report and the notice for customers are in English, Japanese and Chinese. The sample is the online shop of an invented British wholesaler, Brackenmoor Trading Ltd.

![An outage: the changes before the stop, the most suspicious one first](docs/img/en/cause.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#pulsewatch"><img src="docs/intro.en.png" width="440" alt="Video: PulseWatch AI in 49 seconds"></a>

Video: [PulseWatch AI in 49 seconds](https://yirenqiao.github.io/workplace-ai-tools/#pulsewatch), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> What it shows is **a guess**. It is called a guess until a person has confirmed it. The program does not repair anything by itself.

## What it does

1. **Notices first**: it checks URLs, ports and scheduled jobs at a fixed interval, and alerts you after several failures in a row. Things that stop together become one outage. It also shows where the outage started, for example "It started with the database".
2. **Finds changes by itself**: versions, settings files (which item changed from what to what, with passwords masked), new certificates and their end dates, disk space, and sudden rises in traffic. Other changes are written down by a person, or sent by a script with one line.
3. **Lists the changes before the stop, the most likely cause first**: it does not simply pick the last change. It reads the notes that people write ("new pw for svc_portal", "works at the exchange, night of 28th/29th", "restart later") and gives points for the symptom, the error text, the system, the time between change and stop, and whether undoing the change fixed the problem. You can see how all the points were given.
4. **Says so when it does not know**: if no change fits, it answers that nothing was found.
5. **Shows how it was fixed last time**: it looks for similar cases among past outages whose cause a person has confirmed, and shows how they were handled.
6. **Writes the reports**: an internal outage report and a notice for customers, in the language of the screen, as Word files. It checks them for internal addresses, and for a cause that is stated as certain although nobody has confirmed it.
7. **Lets you try it with a real stop**: a small sample shop (4 systems) really runs inside your PC. Eight buttons really break it. You need no external service.

![When it stops: the alert, the systems being watched, and the buttons that break the sample shop](docs/img/en/stopped.png)

## Running it

Windows: extract the zip and double-click `Start_PulseWatchAI.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/11-pulsewatch
```

```bash
python -m pulsewatch
```

The browser opens `http://127.0.0.1:8775/`.

## Measured results

Measured on 28 December 2026 with 50 English outage records from 5 invented British organisations, with 209 changes and 40 past outages in total. A writer who had not seen this program made them (generative AI, working only from a description of the task). **The rules were finished and committed before this set was opened, and the rules were run on it once.** They were not changed afterwards.

**Guessing without AI**

| | Result |
|---|---|
| In 40 outages the cause is in the record. The right change came first | **28 of 40 (70%)** |
| Same 40 outages. The right change was among the first three | 35 of 40 (88%) |
| For comparison: always choosing "the last change" | 13 of 40 (33%) |
| In 10 outages the cause is not in the record. It answered that nothing was found | 6 of 10. In the other 4 it named an unrelated change, once as "Strong" |
| In 23 outages there is a similar past outage. It showed that one | 22 of 23 |
| In 27 outages there is no similar one. It showed none | 23 of 27 |

**The weak points**: in 5 of the 40 outages it said "nothing found" although the cause was in the record, and in 4 of 10 it blamed an unrelated change. This is why the program says "a guess", and does not treat a change as the cause until a person has confirmed it.

**The same 50 outages given to an AI (Qwen3.5 4B)** (one of GitHub's standard Linux machines, 4 threads, 15.3 GB of memory, no GPU; 27 seconds per outage on average)

| | Rules | AI |
|---|---|---|
| Right in the 40 outages that have a cause in the record | 28 | 29 |
| Answered "none" in the 10 outages that have no cause in the record | 6 | 0 |
| All 50 | 34 | 29 |

**The AI never said that no change fits**, so it is a second opinion and does not replace the rules. In 21 outages both gave the same answer, and 19 of these were right. When the answers differed (28 outages), the rules were right in 14 and the AI in 10: check both. The AI gets the list in the order that the rules made. One answer was thrown away because it named no source. This is the second run: the first one (27 of 40, also 0 of 10) was repeated without a change to this app, because shared code of the other apps may have been mixed into it.

- The rules were tuned with 50 other outages from 5 other invented organisations. There they now get 40 of 40 and 10 of 10 (the AI 30 of 50). The gap to 28 of 40 shows how much such rules fit themselves to the notes they were made with. **The 28 is the number to go by.**
- The records are made up, so **these numbers do not show how often the guess would be right in a real company.** In real outages, it is probably more common that the change was not recorded.
- Japanese notes are read as well. The Japanese sets of the first version (100 outages) are still in the tests and give the same numbers as before: 31 of 40 on the set for the final measurement. Not measured: notes in Chinese, answers of the AI in Japanese or Chinese, and the polishing of the reports.
- The sample shop has eight scenarios. In the five with a cause, the right change comes first. In the three without one, the program answers that nothing was found (the automated tests really break the shop every time to confirm this). The sample is checked every 2 seconds, and the alert comes a few seconds after the stop. With the usual interval of 60 seconds, it takes 1 to 2 minutes.

You can repeat the measurement with `python apps/11-pulsewatch/scripts/quality.py`. The records and the answers are included.

## How it works

```
Checks (HTTP, port, heartbeat)
  ├─ several failures in a row? ─→ one outage (what stopped together, where it started) ─────┐
  └─ compare with the last check ─→ changes (version, settings, certificate, disk, traffic) ─┤
Changes written by a person or sent by a script ─────────────────────────────────────────────┤
  ┌──────────────────────────────────────────────────────────────────────────────────────────┘
  ▼
Go back 7 days and give points ─→ a guess with its evidence ──┐
Past outages confirmed by a person ─→ find similar ones ──────┤
                                                              ▼
                                    internal report / notice for customers ─→ check
```

- **It starts at the first failure**: it goes back from the time of the first failed check, not from the time of the alert.
- **It considers changes that take effect later**: a setting noted as "takes effect at the next restart", and the restart after it. A certificate with "4 days left", and a stop 4 days later. A note that names a day to come ("general sale Tuesday 10 am", "goes up on the 1st"), and a stop on that day.
- **Undoing the change fixed it**: if an item goes back to its old value during the outage and the system then works again, this counts as a strong hint and adds points.
- **It only looks**: it sends an ordinary GET, or opens and closes a port. It never goes to addresses that hand out cloud credentials (such as 169.254.169.254), not even after a redirect. For anything outside this PC, you must confirm that you run the system or have permission, and there is a shortest interval (30 seconds inside the company, 60 seconds outside).
- **It keeps no passwords**: in settings files and in error texts, anything that looks secret is masked before it is saved.

The way of checking, the decision that something has stopped, and the idea of grouping come from my own PulseWatch (Java, 07-sre-pulsewatch in [1219](https://github.com/yirenqiao/1219)). Finding changes, guessing the cause, past incidents, reports and the sample shop are new.

### What the AI does

The AI has only two jobs. The program works without either of them.

- **It picks the change that fits from the list and writes the reason**: an answer is thrown away if it has no source number, contains a number that is not in the facts, or sounds certain. The last check is a list of words and does not catch every certain sentence; the screen calls every answer of the AI a guess.
- **It polishes the text of the report**: the program compares the two texts, to make sure that no time, number, heading, "guess" or "possibly" has disappeared.

The model is asked and answers in the language of the screen. This information shows where your systems are weak, so it is never sent to a commercial API. Only the in-house model is used.

### From other software

Three tools are available over MCP: the list of states, the recent outages, and the record of changes (`http://127.0.0.1:8775/mcp`). Addresses and error texts are not handed over.

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/11-pulsewatch/tests
```

They include 8 tests that really break the sample shop, end-to-end tests of the screens (PC and smartphone sizes), and checks of the three languages.

## What it cannot do

- It does not repair, restart or reconfigure anything.
- **If the PC that runs this program stops, the watching stops too.** It does not replace monitoring from outside.
- A change that was not recorded cannot become a candidate. Changes in settings files are found only for files on the same PC.
- It cannot directly see broken hardware or a lack of memory.
- It does not check pages that need a login, or pages whose layout is broken.
- Alerts go only to the screen, to PC notifications and to a webhook. There is no mail and no phone call.
- The rules look for words. A note that says nothing about what was changed ("did the thing for Karen") gives them nothing to go by.
- It has not been tried on the systems of a real company yet.

This is a personal project. Generative AI was used for the design, the code and the evaluation records. The sample company and all incidents are fictional.
