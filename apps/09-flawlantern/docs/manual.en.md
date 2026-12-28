# FlawLantern Guide

## What it is

A program where, on a single screen, you can practise **attacking a weak point, fixing it, and trying the attack again**: it reads the report of the scanner OWASP ZAP, **takes out the false alarms**, puts the rest in order of urgency, and writes a **vulnerability report** in the language of the screen.

Attacks reach only the **practice shop that this program started itself**. There is no place anywhere to enter another address. The target is fixed in the code to `127.0.0.1` and the process it started; every other address is refused.

**It misses things.** It does not prove that the range it looked at has no weak points.

## Starting it

### Windows

1. Right-click `FlawLantern-windows.zip` and choose "Extract All".
2. Double-click `Start_FlawLantern.bat` in the extracted folder.
3. The browser opens and the first-time setup begins.

> If "Windows protected your PC" appears, choose "More info" → "Run anyway". It shows because this is a personal, unsigned program.

To stop, close the black window.

### First-time setup (once)

1. It checks the performance of the PC. The result is not sent anywhere.
2. It suggests an AI model that fits the PC. Nothing is downloaded until you press "Download".
3. **AI is optional.** Even if you choose "Start without AI", the practice ground, the sorting of alerts and the report all work. AI only gives an opinion on an alert the rules could not decide, and improves the wording of the summary.

## Try it in five minutes

No AI and no Docker needed.

### Practice ground: attack → notice → fix → again

1. Open the **Practice ground**. It contains a made-up shop, "Wexcliffe Harbour Stores", with ten weak points left in on purpose.
2. Open the first one, **"The database can be read from outside"**.
3. Press **Attack**. Crafted text in the search box reads out the customer list. Once it reaches the marker planted in the made-up data, the attack stops there.
4. Look at stage 2, "Does the monitoring notice?". If BreachLantern (app 08) is running, you can see whether it noticed; if not, the small check of this app answers instead.
5. Press **"Fix it and restart the shop"**. What changed in the program (before and after) is shown in colour.
6. At stage 4 press **"Attack again"**. The same attack no longer gets through, and the ordinary search still works.

![One weak point](img/en/lesson.png)

- **"Play it through"** runs these four steps one after another.
- Some weak points, such as "Other people's data can be opened", **leave no trace in the log**. The monitoring cannot see them, so they are moved up the list.
- **"Try every weak point that is still open"** runs all ten at once.

### Results: take out the false alarms, put them in order

1. Open **Results**. Sample reports are there: what the real ZAP found in the practice shop and in OWASP Juice Shop.
2. Open "Wexcliffe Harbour Stores". It reads each alert again, **takes out the false alarms**, and lists the weak points to fix, the most urgent first.
3. The order is the **CVSS v3.1** score of the kind (the code computes it), combined with how certain it is and whether the monitoring can notice it. You can open the breakdown of the score on the spot.
4. Open "Error pages give away internal details" under **"Removed as false alarms"**. The shop has a news page that quotes an old error message, and the scanner took it for a real error. The page shows why it is a false alarm, with the words of the response.
5. For an alert you are unsure about, press **"Ask the AI"**. The AI reads the response and gives an opinion, but it is not used if its evidence cannot be found in the response. **A person decides.**

![Sorting the alerts](img/en/report.png)

### The report

1. Press "Make the report". The summary, the list of weak points, the evidence and fix for each one, and the false alarms with the reasons go in, in the language of the screen.
2. Numbers and lists are counted and written by the program. **Only the summary** can be changed. "Improve the wording with AI" makes the text easier to read. The program checks that no number or name is lost and that no unproven "it is safe" is added.
3. On the cover, write the customer's company name, the tester and the period.
4. Press **"Download as Word"** to get a .docx.

## Reading your own report

If you have a ZAP report of your own site, you can read it again.

1. In ZAP, scan and export the report in the **"traditional-json-plus"** format (it contains the server's responses; without them the false alarms cannot be sorted).
2. In Results, choose that JSON. It only reads; the site named in the report is never contacted.
3. **A report of your own site is treated as confidential.** Neither the summary nor the text for the AI opinion is sent to a commercial API; only the in-house model is used.

> This program reads a tool's report. The ZAP that scans your site is a separate thing you provide.

## With Docker

If Docker Desktop is running, you can check **with the real tools**.

1. Press "Start the check" below Results.
2. It starts the practice app **OWASP Juice Shop**, checks it with the scanner **ZAP**, and adds the report to the list. It takes about 5 to 10 minutes.
3. Juice Shop and ZAP run only inside a **network of their own that has no way out**. About 4 GB are downloaded first.

The practice ground and the sample reports work fully without Docker.

## The features

- **Practice ground**: ten weak points, in three stages: attack, monitoring, fix.
- **One weak point**: attack, monitoring, fix and retest, on one screen.
- **Results**: per report, the counts of real / for a person / false, and the order in which to fix them.
- **Sorting the alerts**: for each alert, whether it is real or false, and why.
- **The report**: a Word file (.docx) in the language of the screen.
- **Savings**: an estimate of the time saved by sorting and writing (the assumptions can be changed).

## When something is wrong

| Symptom | Where to look |
|---|---|
| "The practice shop is not responding" | Press again to restart the shop. |
| The monitoring stays on "Small check" | Start BreachLantern (app 08); it is found by itself and knows more kinds. |
| "Start the check" (Docker) cannot be pressed | Start Docker Desktop. |
| The AI opinion is always "cannot tell" | A small model cannot decide when the response is long. Choose a larger model, or decide yourself. |

## Where the data lives

Reports, decisions, the record of the practice and the models are all in this folder.

- Windows: `%LOCALAPPDATA%\GenbaAI`

To back up, close the program first, then copy this folder.

## What it cannot do

- **Finding weak points is the work of the scanner (ZAP).** This program reads its report again and builds a place to practise. The only automatic check of a site is "Start the check" with Docker, and its target is fixed to the practice Juice Shop.
- **The only thing it can attack is the practice shop it started.** There is no field for another address. This is a safety limit and cannot be removed.
- The sorting of false alarms reads **only the recorded response**. For a report without the responses (such as ZAP's "traditional-json"), most are left to a person.
- It does not force a decision on an unclear case; it leaves it under "For a person to look at".
- A CVSS score is the value for the **usual case** of a kind. The real weight depends on how the system is built.
- The report is a draft. Checking the facts and deciding whether to give it to the customer are done by a person.
- The Windows build is started once on a real Windows before each release. The practice itself was only checked with Wine on Linux.

## Sources and licences

- The practice app **OWASP Juice Shop** (MIT) and the scanner **OWASP ZAP** (Apache-2.0) run in Docker and are not part of the distribution. Each LICENSE was checked before use (checked 2026-12-27).
- The CVSS v3.1 computation follows FIRST, "Common Vulnerability Scoring System v3.1: Specification Document", 7.1.
- The rules for attack strings and part of the log reading were moved from the author's app BreachLantern (apps/08 in this repository).
- Data used only for measurement, not shipped, is described in the README.
- Code and text are Apache-2.0. A personal project; most of the code was written with generative AI.
