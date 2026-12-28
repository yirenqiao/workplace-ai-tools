# VulnDojo

**Practise on the weak points of your own systems.** VulnDojo reads the report of the scanner OWASP ZAP again, **takes out the false positives**, puts the rest in order of repair, and writes a vulnerability report. You can then practise the vulnerabilities it found on one screen: **attack, see whether the monitoring notices, repair, and attack again**.

The interface is in English, Japanese and Chinese. The vulnerability report and the pages of the practice shop are in Japanese.

日本語: [README.ja.md](README.ja.md)

![One weak point: SQL injection against the practice shop in four steps, from the attack to the retest after the repair](docs/img/en/lesson.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> Attacks reach only the practice shop that this software started itself. There is no place where you can enter the address of a target. It misses things. It does not guarantee that there are no vulnerabilities.

## What it does

1. **Attack, detect, repair, attack again.** A fictional shop has 10 vulnerabilities left in on purpose. You really attack one of them, check whether [LogSentinel AI](../08-logsentinel/) (app 08) notices, replace the program with the repaired one, and confirm that the same attack no longer gets through. The lines that changed in the program are shown in colour.
2. **Shows which attacks leave no trace in the log.** An attack that changes a number to see another customer's order (IDOR) does not show up in the log. Monitoring cannot notice it, so it moves up in the order of repair.
3. **Reads the scanner's alerts again and takes out false positives.** Each alert in the ZAP report is compared with the recorded response, and sorted into real, for a person to check, or false positive. For a false positive, it shows the reason with the text of the response.
4. **Decides the order of repair by a score.** The CVSS v3.1 score of each kind of vulnerability (calculated by code) is combined with how certain the finding is and whether the monitoring can notice the attack. You can open the breakdown of the score on the spot.
5. **Writes a vulnerability report in Japanese.** The Word file contains the summary, the list of vulnerabilities, the evidence and the repair for each one, and the false positives with the reasons. The program counts the numbers and writes the lists. Only the text of the summary can be edited.
6. **Uses AI only for an opinion on unclear alerts.** When the rules cannot decide, the AI reads the response and gives an opinion. If its evidence cannot be found in the response, the opinion is not used. A person decides.

## Running it

Windows: extract the zip file and double-click `Start_VulnDojo.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/09-vulndojo
```

```bash
python -m vulndojo
```

The browser opens `http://127.0.0.1:8773/`. Two sample reports are included: the results of scanning the practice shop and OWASP Juice Shop with the real ZAP.

## Safety limits

This is the most important part of this software.

- **The target of the attacks is fixed in the code.** The practice ground attacks only the practice shop that this software started (`127.0.0.1` and that process). There is no place to enter an address, not on the screen, not in the API and not in the settings. Any attempt to send to another address is refused (the tests confirm this).
- **The practice shop is harmless.** Its data is fictional and exists only in memory. Its files are a read-only table, and no request reaches the real disk. The database allows only reading, and queries that run too long are stopped. The shop ends when this software ends.
- **The attacks are only harmless checks.** They stop as soon as they reach a marker planted in the fictional data of the shop. They contain no malicious code. They are not a tool that can be used against other targets.
- **With Docker, nothing goes outside either.** OWASP Juice Shop and ZAP run only inside a network of their own that has no connection to the outside (`--internal`). The target is fixed to the Juice Shop used for practice.

## Measured results

The sorting of alerts was measured with ZAP reports of 14 fictional organizations, **written separately by a generative AI that had not seen this program**. One set (6 organizations, 178 alerts) was used to tune the rules. The other set (8 organizations, 197 alerts) was measured **only once**, after the rules were final. The numbers come from a comparison with the correct answers that were written together with the reports. No AI was used for the sorting.

**The 8 organizations measured only once, after the rules were final (197 alerts)**

| | Result |
|---|---|
| Real vulnerabilities that need a repair (84): kept | 71 (6 were left to a person, 7 were wrongly taken out as false positives) |
| Alerts that were not real (113): taken out as false positives | 90 (10 were left to a person, 13 were wrongly kept) |
| Marked as "Proved" | 31, of which 29 were correct |

- Most of the 7 that were wrongly taken out were alerts with **no response body in the report** (time-based attacks and blind ones). Without a response, the rules have nothing to decide on.
- Unclear alerts are not forced into a decision. They stay under "A person has to look".
- In the 6 organizations used for tuning (178 alerts), 75 of 76 real vulnerabilities were kept and 0 were wrongly taken out. **The rules were tuned after seeing the answers, so these numbers do not show how well it works on reports it has never seen.** The numbers for the 8 organizations, which the final rules had never seen, are closer to its real ability.

You can repeat the same measurement with `python apps/09-vulndojo/scripts/quality.py`. The reports of the 14 organizations and the correct answers are included.

**With help from the AI** (Qwen3.5 4B, a PC without a GPU): the model was asked about 18 alerts that the rules could not decide. 4 opinions were right, 4 were wrong, and in 10 cases it could not decide. **A small model is not reliable here. That is why its opinion is not used for the decision and is only a reference for the person.**

## How it works

```
ZAP report (traditional-json-plus)
   │
   ▼
Read each response again (rules) ───┬──→ real / for a person / false positive ──┐
 - does it expose error details?    │                                           ├──→ order by score
 - is it a rejection message        └──→ CVSS v3.1 score of each kind ──────────┘         │
   or a text for readers?                                                                 ▼
                                                            vulnerability report (Japanese)

Practice shop (10 vulnerabilities)
   │
   ▼
Attack (harmless) ──→ does LogSentinel AI ──→ repair ──→ attack ──→ add the app's own checks
                      notice it?                         again       of the shop to the results
```

- **Alerts are confirmed by the response.** An HTTP 200 alone does not make an alert real. The rules read the response body: does it show a database error, was the input escaped into a harmless form, is it a rejection message or a text for readers?
- **When in doubt, a person decides.** Alerts that the rules cannot decide are not thrown away. They stay under "A person has to look". Their score is also multiplied by the certainty, which lowers it.
- **The rules for attack strings were taken from the author's [LogSentinel AI](../08-logsentinel/).**

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/09-vulndojo/tests
```

The tests check:

- that the function that sends attacks accepts nothing but a path (no address, no host name, no redirect to another site)
- that every attack of the practice ground connects only to the one port of the shop that was started
- that it stops without even sending the key if another program has taken the place of the shop
- that the shop listens only on 127.0.0.1, cannot read real files, has a read-only database, and ends when its parent process ends
- that attacks on the 10 vulnerabilities get through before the repair and fail after it
- that the sorting for the 14 organizations does not get worse than the numbers measured when the rules were final
- that an opinion of the AI is accepted only with words that stand in the response
- that information about vulnerabilities is not sent to commercial APIs
- the texts in the three languages
- every operation on the screen (PC and phone sizes)

## What it cannot do

- **Finding vulnerabilities is the work of the scanner (ZAP).** This software reads the scanner's report again and gives you a place to practise. The only automatic scan of a site is "Start the check", which uses Docker, and its target is fixed to the Juice Shop used for practice.
- **The only thing it can attack is the practice shop that it started.** This is a safety limit and cannot be removed.
- False positives are sorted only by reading the recorded responses. If a report contains no responses, most alerts are left to a person.
- The CVSS scores are values for the **usual case** of each kind. The real severity depends on how the system is built.
- The reports used for the measurement are fictional and were made by generative AI. **They differ in some ways from the reports of the real ZAP.** Only the two samples (the practice shop and Juice Shop) were scanned with the real ZAP.
- The vulnerability report is a draft. A person checks the facts and decides whether to give it to a customer.
- The Windows version has only been checked with Wine on Linux: the start, and the sequence of attack, repair and retest. **The check on a real Windows is still to be done.**

## Sources and licence

- The practice app [OWASP Juice Shop](https://github.com/juice-shop/juice-shop) (MIT) and the scanner [OWASP ZAP](https://www.zaproxy.org/) (Apache-2.0) run in Docker. They are not included in the download. The LICENSE of each was checked before use (checked on 2026-12-27).
- The CVSS v3.1 calculation follows FIRST, "Common Vulnerability Scoring System v3.1: Specification Document", section 7.1.
- The rules for attack strings and part of the code that reads web logs were taken from the author's work [LogSentinel AI](../08-logsentinel/) (apps/08 in the same repository).
- The fictional reports used for the measurement are in `apps/09-vulndojo/tests/reports/` in this repository (made by generative AI).
- The code and texts are under Apache-2.0. This is a personal project, and most of the code was written with generative AI.
