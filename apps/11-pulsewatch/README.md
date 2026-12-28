# PulseWatch AI

**It notices that a system has stopped before its users do, and finds what changed before the stop.** When a web site or an internal system stops, it goes back in time through the changes before the stop (releases, settings, certificates, disk space, traffic and so on) and lists them, the most likely cause first, each with its evidence.

The interface and the sample shop are in English, Japanese and Chinese. The incident report and the notice for customers are written in Japanese only.

日本語: [README.ja.md](README.ja.md)

![An outage: the changes before the stop, the most suspicious one first](docs/img/en/cause.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> What it shows is **a guess**. It is called a guess until a person has confirmed it. The program does not repair anything by itself.

## What it does

1. **Notices first**: it checks URLs, ports and scheduled jobs at a fixed interval, and alerts you after several failures in a row. Things that stop together become one outage. It also shows where the outage started, for example "It started with the database".
2. **Finds changes by itself**: versions, settings files (which item changed from what to what, with passwords masked), new certificates and their end dates, disk space, and sudden rises in traffic. Other changes are written down by a person, or sent by a script with one line.
3. **Lists the changes before the stop, the most likely cause first**: it does not simply pick the last change. It gives points for the symptom, the error text, the target, the time between change and stop, and whether undoing the change fixed the problem. You can see how all the points were given.
4. **Says so when it does not know**: if no change fits, it answers that nothing was found.
5. **Shows how it was fixed last time**: it looks for similar cases among past incidents whose cause a person has confirmed, and shows how they were handled.
6. **Writes the reports**: an internal incident report and a notice for customers (in Japanese, as Word files). It checks them for internal addresses, and for a cause that is stated as certain although nobody has confirmed it.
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

Measured on 27 December 2026. The test data is 50 incident records from 5 fictional companies, with 233 changes and 40 past incidents in total. Generative AI that had not seen this program made them. **The rules were frozen before this data was used for the first time.** After that, I added a few rules while running the sample shop (for example, how many checks were still fine after a change, and certificates that have expired). The numbers on this data did not change.

**Guessing without AI**

| | Result |
|---|---|
| In 40 incidents the cause is in the record. The correct change came first | **31 of 40 (78%)** |
| Same 40 incidents. The correct change was among the first three | 36 of 40 (90%) |
| For comparison: always choosing "the last change" | 13 of 40 (33%) |
| In 10 incidents the cause is not in the record. It answered that nothing was found | 5 of 10. In the other 5 it named an unrelated change |
| In 24 incidents there is a similar past incident. It showed that one | 19 of 24 |
| In 26 incidents there is no similar one. It showed none | 25 of 26 |

**The weak point is an incident whose cause is not in the record.** In half of these, it lists an unrelated change as "Possible". This is why the program says "a guess", and does not treat a change as the cause until a person has confirmed it.

**The same 50 incidents given to an AI (Qwen3.5 4B)** (PC without a GPU, 14 seconds per incident on average)

| | Rules | AI |
|---|---|---|
| Correct in the 40 incidents that have a cause in the record | 31 | 34 |
| Answered "none" in the 10 incidents that have no cause in the record | 5 | 1 |
| All 50 | 36 | 35 |

In 29 incidents the rules and the AI gave the same answer, and 26 of these answers were correct. When the answers differ, check both. The AI gets the list in the order that the rules made.

- To tune the rules, I used 50 other incidents from 5 other companies (34 of 40 there).
- The records are made up, so **these numbers do not show how often the guess would be right in a real company.** In real incidents, it is probably more common that the change was not recorded.
- The sample shop has eight scenarios. In the five with a cause, the correct change comes first. In the three without one, the program answers that nothing was found (the automated tests really break the shop every time to confirm this). The alert came 2 to 4 seconds after the stop when the checks failed in a row. The sample is checked every 2 seconds. With the usual interval of 60 seconds, it takes 1 to 2 minutes.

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
- **It considers changes that take effect later**: a setting noted as "takes effect at the next restart", and the restart after it. A certificate with "4 days left", and a stop 4 days later.
- **Undoing the change fixed it**: if an item goes back to its old value during the outage and the system then works again, this counts as a strong hint and adds points.
- **It only looks**: it sends an ordinary GET, or opens and closes a port. It never goes to addresses that hand out cloud credentials (such as 169.254.169.254), not even after a redirect. For anything outside this PC, you must confirm that you run the system or have permission, and there is a shortest interval (30 seconds inside the company, 60 seconds outside).
- **It keeps no passwords**: in settings files and in error texts, anything that looks secret is masked before it is saved.

The way of checking, the decision that something has stopped, and the idea of grouping come from my own PulseWatch (Java, 07-sre-pulsewatch in [1219](https://github.com/yirenqiao/1219)). Finding changes, guessing the cause, past incidents, reports and the sample shop are new.

### What the AI does

The AI has only two jobs. The program works without either of them.

- **It picks the change that fits from the list and writes the reason**: an answer is thrown away if it has no source number, contains a number that is not in the facts, or claims to be certain.
- **It polishes the text of the report**: the program compares the two texts, to make sure that no time, number, heading, "guess" or "possibly" has disappeared.

This information shows where your systems are weak, so it is never sent to a commercial API. Only the in-house model is used.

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
- It has not been tried on the systems of a real company yet.

This is a personal project. Generative AI was used for the design, the code and the evaluation records. The sample company and all incidents are fictional.
