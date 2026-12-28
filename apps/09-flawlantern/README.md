# FlawLantern

**Practise on the weak points of your own systems.** FlawLantern reads the report of the scanner OWASP ZAP again, **takes out the false positives**, puts the rest in order of repair, and writes a vulnerability report. You can then practise the vulnerabilities it found on one screen: **attack, see whether the monitoring notices, repair, and attack again**.

The screens and the vulnerability report are in English, Japanese or Chinese, whichever you choose. The practice shop and all sample data are in English.

![One weak point: SQL injection against the practice shop in four steps, from the attack to the retest after the repair](docs/img/en/lesson.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#flawlantern"><img src="docs/intro.en.png" width="440" alt="Video: FlawLantern in 53 seconds"></a>

Video: [FlawLantern in 53 seconds](https://yirenqiao.github.io/workplace-ai-tools/#flawlantern), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> Attacks reach only the practice shop that this software started itself. There is no place where you can enter the address of a target. It misses things. It does not guarantee that there are no vulnerabilities.

## What it does

1. **Attack, detect, repair, attack again.** A fictional shop has 10 vulnerabilities left in on purpose. You really attack one of them, check whether [BreachLantern](../08-breachlantern/) (app 08) notices, replace the program with the repaired one, and confirm that the same attack no longer gets through. The lines that changed in the program are shown in colour.
2. **Shows which attacks leave no trace in the log.** An attack that changes a number to see another customer's order (IDOR) does not show up in the log. Monitoring cannot notice it, so it moves up in the order of repair.
3. **Reads the scanner's alerts again and takes out false positives.** Each alert in the ZAP report is compared with the recorded response, and sorted into real, for a person to check, or false positive. For a false positive, it shows the reason with the text of the response.
4. **Decides the order of repair by a score.** The CVSS v3.1 score of each kind of vulnerability (calculated by code) is combined with how certain the finding is and whether the monitoring can notice the attack. You can open the breakdown of the score on the spot.
5. **Writes a vulnerability report.** The Word file is written in the language of the screen (English by default) and contains the summary for management, the list of vulnerabilities, the evidence and the repair for each one, and the false positives with the reasons. The program counts the numbers and writes the lists. Only the text of the summary can be edited.
6. **Uses AI only for an opinion on unclear alerts.** When the rules cannot decide, the AI reads the response and gives an opinion. If its evidence cannot be found in the response, the opinion is not used. A person decides.

## Running it

Windows: extract the zip file and double-click `Start_FlawLantern.bat`.

From source:

```bash
pip install -e packages/ai-core -e apps/09-flawlantern
```

```bash
python -m flawlantern
```

The browser opens `http://127.0.0.1:8773/`. Two sample reports are included: the results of scanning the practice shop and OWASP Juice Shop with the real ZAP 2.17.1. The shop, "Wexcliffe Harbour Stores", was scanned on 28 December 2026 with `scripts/zap_on_the_range.py`. The report was not edited, except that `scripts/make_samples.py` took out the key of the shop and replaced the port and the folder of the PC it ran on.

## Safety limits

This is the most important part of this software.

- **The target of the attacks is fixed in the code.** The practice ground attacks only the practice shop that this software started (`127.0.0.1` and that process). There is no place to enter an address, not on the screen, not in the API and not in the settings. Any attempt to send to another address is refused (the tests confirm this).
- **The practice shop is harmless.** Its data is fictional and exists only in memory. Its files are a read-only table, and no request reaches the real disk. The database allows only reading, and queries that run too long are stopped. The shop ends when this software ends.
- **The attacks are only harmless checks.** They stop as soon as they reach a marker planted in the fictional data of the shop. They contain no malicious code. They are not a tool that can be used against other targets.
- **With Docker, nothing goes outside either.** OWASP Juice Shop and ZAP run only inside a network of their own that has no connection to the outside (`--internal`). The target is fixed to the Juice Shop used for practice.

## Measured results

The sorting of alerts was measured with ZAP reports of 12 fictional British organisations (a leisure trust, a vet, a record office, a harbour, a local radio station and so on), **written by a generative AI that had not seen this program**, together with the correct answers. One set (5 organisations, 172 places with an alert) was used to tune the rules. The other set (7 organisations, 203 places) was measured **only once**, on 28 December 2026, after the rules were final. Only one thing was corrected afterwards: `shop.co.uk` and `other.co.uk` now count as two different sites. The reports contain no such names, so the numbers did not change. No AI was used for the sorting.

**The 7 organisations measured only once, after the rules were final (203 places)**

| | Result |
|---|---|
| Real vulnerabilities that need a repair (95): kept | 82 (3 were left to a person, 10 were wrongly taken out) |
| Alerts that were not real, or only remarks (108): taken out | 81 (9 were left to a person, 18 were wrongly kept) |
| Marked as "Proved" | 30, of which 26 were correct |

- Of the 10 that were wrongly taken out, 5 were alerts that ZAP itself raises only as a remark (a comment in the page, a time stamp, Base64 text, a page that shared caches may keep) and that gave something away all the same. 2 were raw error messages of Perl and VBScript, whose form the rules do not know.
- The 4 that were wrongly marked as "Proved" all contained the right words in the wrong place: a lot number that looks like an Oracle error, a radio programme called "Index of /music", a public list of fees inside a redirect, and a text inside a JavaScript string.
- Unclear alerts are not forced into a decision. They stay under "For a person to look at".
- In the set used for tuning (172 places), 72 of 74 real vulnerabilities were kept and 1 was wrongly taken out. **The rules were tuned after seeing the answers, so these numbers do not show how well it works on reports it has never seen.** The numbers in the table are closer to its real ability.

You can repeat the same measurement with `python apps/09-flawlantern/scripts/quality.py`. The reports and the correct answers are included.

**With help from the AI** (Qwen3.5 4B; one of GitHub's standard Linux machines, 4 threads, 15.3 GB of memory, no GPU; 28 December 2026): the model was asked about the 12 kinds of alert in both sets that the rules could not decide. 8 opinions were right, 1 was wrong, and 3 led to nothing (twice its evidence was not in the response, once there was no response to read). An opinion took 8 to 24 seconds. **This looks better than it is:** 8 of the 9 opinions were "false alarm", often for a general reason ("a standard page"), and the wrong one waved a real weak point through. That is why the opinion never decides anything and is only a hint for the person. The model also improved the wording of both sample summaries in 21 and 15 seconds; the check found no lost and no invented numbers or names.

**Japanese sites.** The rules still read Japanese pages. An earlier version was measured once with 8 fictional Japanese organisations: 71 of 84 real vulnerabilities were kept and 7 were wrongly taken out. The rules have changed since then, so those reports (with 6 more in `tests/reports/`) now only make sure that the sorting does not get worse.

## How it works

```
ZAP report (traditional-json-plus)
   │
   ▼
Read each response again (rules) ───┬──→ real / for a person / false positive ──┐
 - does it expose error details?    │                                           ├──→ order by score
 - is it a rejection message        └──→ CVSS v3.1 score of each kind ──────────┘         │
   or a text for readers?                                                                 ▼
                                                            vulnerability report (Word)

Practice shop (10 vulnerabilities)
   │
   ▼
Attack (harmless) ──→ does BreachLantern ──→ repair ──→ attack ──→ add the app's own checks
                      notice it?                         again       of the shop to the results
```

- **Alerts are confirmed by the response.** An HTTP 200 alone does not make an alert real. The rules read the response body: does it show a database error, was the input escaped into a harmless form, is it a rejection message or a text for readers?
- **When in doubt, a person decides.** Alerts that the rules cannot decide are not thrown away. They stay under "For a person to look at". Their score is also multiplied by the certainty, which lowers it.
- **The rules for attack strings were taken from the author's [BreachLantern](../08-breachlantern/).**

## Tests

```bash
pip install pytest playwright && playwright install chromium
```

```bash
pytest packages/ai-core/tests apps/09-flawlantern/tests
```

The tests check:

- that the function that sends attacks accepts nothing but a path (no address, no host name, no redirect to another site)
- that every attack of the practice ground connects only to the one port of the shop that was started
- that it stops without even sending the key if another program has taken the place of the shop
- that the shop listens only on 127.0.0.1, cannot read real files, has a read-only database, and ends when its parent process ends
- that attacks on the 10 vulnerabilities get through before the repair and fail after it
- that the sorting of the labelled reports (12 English and 14 Japanese ones) does not get worse than the numbers measured when the rules were final
- that an opinion of the AI is accepted only with words that stand in the response
- that information about vulnerabilities is not sent to commercial APIs
- the texts and the report in the three languages, and that the English screens, report, prompts and shop contain no Japanese
- every operation on the screen (PC and phone sizes)

## What it cannot do

- **Finding vulnerabilities is the work of the scanner (ZAP).** This software reads the scanner's report again and gives you a place to practise. The only automatic scan of a site is "Start the check", which uses Docker, and its target is fixed to the Juice Shop used for practice.
- **The only thing it can attack is the practice shop that it started.** This is a safety limit and cannot be removed.
- False positives are sorted only by reading the recorded responses. If a report contains no responses, most alerts are left to a person.
- The CVSS scores are values for the **usual case** of each kind. The real severity depends on how the system is built.
- The reports used for the measurement are fictional and were made by generative AI. **They differ in some ways from the reports of the real ZAP.** Only the two samples (the practice shop and Juice Shop) were scanned with the real ZAP.
- The rules read English and Japanese pages. Pages in other languages are not measured, and more of their alerts will be judged wrongly or left to a person.
- The vulnerability report is a draft. A person checks the facts and decides whether to give it to a customer.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published. The sequence of attack, repair and retest was only checked with Wine on Linux.

## Sources and licence

- The practice app [OWASP Juice Shop](https://github.com/juice-shop/juice-shop) (MIT) and the scanner [OWASP ZAP](https://www.zaproxy.org/) (Apache-2.0) run in Docker. They are not included in the download. The LICENSE of each was checked before use (checked on 2026-12-27). The sample report of the practice shop was made with ZAP itself, without Docker.
- The CVSS v3.1 calculation follows FIRST, "Common Vulnerability Scoring System v3.1: Specification Document", section 7.1.
- The rules for attack strings and part of the code that reads web logs were taken from the author's work [BreachLantern](../08-breachlantern/) (apps/08 in the same repository).
- The fictional reports used for the measurement are in `apps/09-flawlantern/tests/reports/` in this repository (made by generative AI).
- The code and texts are under Apache-2.0. This is a personal project, and most of the code was written with generative AI.
