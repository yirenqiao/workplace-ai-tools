# LogSentinel AI manual

## What it is

It reads the logs of websites, servers, Windows and VPN gateways and tells you **whether an attack got through**.

Every machine on the internet is attacked hundreds of times a day, and nearly all of it fails. The trouble is the one success that nobody notices, and the report that nobody can write afterwards. LogSentinel AI picks out that one, lists in order what the intruder did next, and drafts four reports for four readers.

**It misses things.** “Nothing found” does not mean “nobody got in”. It does not stop attacks either.

Neither logs nor reports leave your computer.

## Starting

### Windows

1. Right-click `LogSentinelAI-windows.zip` and choose “Extract all”.
2. Double-click `Start_LogSentinelAI.bat` in the extracted folder.
3. The browser opens and the first set-up begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because the program was made by one person and is not signed.

To quit, close the black window.

### First set-up (once)

1. It checks what your computer can do. The result is not sent anywhere.
2. It recommends an AI model that fits. Nothing is downloaded until you press “Download”.
3. **You do not need AI.** Without it, all findings, timelines and the four reports still work. AI only explains single log lines and polishes text.

## Try it in five minutes

One week of logs of the fictional wholesaler Brackenmoor Trading Ltd is included.

1. Open **Today's watch**. Of 11,123 log lines, only two things need a look now. Attacks from 114 addresses are under “Tried, did not get in”.
2. Open **A password was guessed**. From 1:32 on 9 December, 87 passwords were tried; at 2:07 the account “training” opened.
3. Read “What happened” from the top: the customer list in the shared folder was opened, files were packed, a new administrator was made, 1.9 GB went out, and in the end the log was cleared. Two logs, VPN and Windows, became one story.
4. Press the blue **line 120**. It shows that line of the original log.
5. Under “What to do now” press **Done** next to “Take the machine off the network”.
6. Under “What only people know” enter 9 December 2026, 08:15 as the time it was noticed and “Yes” for personal data. The **deadline** for the ICO appears: 12 December, 08:15.
7. Open **For management** and **For customers**: the same facts in words for each reader. Add “Somebody got into FILES01. No customer data was taken.” to the text for customers and save: the check stops it.

![One incident](img/en/incident.png)

## Using it in your company

1. Press “Remove the samples” under Settings and fill in “Your organisation”.
2. Drop files on the page “Logs”. The more you put in together, the more connections show.

| Machine | Which file |
|---|---|
| Website (Apache) | `/var/log/apache2/access.log`, `/var/log/httpd/access_log` |
| Website (nginx) | `/var/log/nginx/access.log` |
| Website (IIS) | `u_ex….log` in `C:\inetpub\logs\LogFiles` |
| Linux logins | `/var/log/auth.log`, `/var/log/secure` |
| Windows logins | Event Viewer → Windows Logs → Security → “Save All Events As”. evtx is best; XML and CSV (English or Japanese texts) work too, and so does `Get-WinEvent … \| Export-Csv` in PowerShell |
| VPN (FortiGate) | event and traffic logs downloaded under “Log & Report” |
| VPN (OpenVPN) | `openvpn.log` |

With web hosting, the control panel usually offers the access log for download. `.gz` files can be dropped as they are.

> Old logs vanish by themselves. If something seems wrong, copy the logs first.

## Functions

### Today's watch

![Today's watch](img/en/today.png)

- **Look at these now**: got in, may have got in, file taken.
- **Keep an eye on**: no success can be shown, but something reacted, for example with server errors.
- **Tried, did not get in**: the daily attacks, grouped by kind.
- **“Looks ordinary, and why”** holds typing errors of staff, a login from a new place in the evening and the like, so you can see why there was no alarm. Read it too: a stolen password can look just like a colleague in a hotel.
- “I have looked at today's result” keeps a record of when a person looked and what the result was.

### One incident

- The large red dot marks the first success, small red dots especially serious actions.
- “Explain with AI” puts one line into plain words. It has no part in the finding.
- **“May have got in” can be wrong.** First ask whether it was a colleague on the road, your IT firm or a planned job.
- If it was a check of your own or the work of a contractor, choose “This address belongs to our own people” or set the status to “Judged harmless”.
- “Some of the opened files sound as if they hold data about people” is a hint from file names. A person has to look at the contents.

### What to do now

The order follows the advice of the NCSC, the British National Cyber Security Centre. Three points are easy to get wrong in a hurry.

- **Do not switch off, do not restart.** Traces in the memory would be lost. (The NCSC leaves the choice to you: if you cannot disconnect a machine and the damage goes on, switching it off can be the lesser evil.)
- **Pull the network cable, switch Wi-Fi off.** Leave the power on.
- **Full virus scans and updates come later.** They overwrite traces.

“Done” keeps the time, which goes into the reports.

### Reports

![Checking the text for customers](img/en/customer.png)

| For | Contents |
|---|---|
| Engineers | reasons, timeline with file and line, addresses to look for, fingerprints of the logs |
| Management | what happened in one sentence, effects, what is not known yet, what to decide, the deadline |
| Customers | what happened, whether data was seen, what it could mean for them, what they can do, contact. No machine names, no IP addresses |
| The ICO | what a report has to contain under article 33 of the UK GDPR, to be copied into the ICO's own form |

- “Check before sending” knows only some wordings. In the last measurement it stopped 24 of 30 sentences that must not go out, so a person has to read every sentence. It points out what must not be written (names of machines and accounts, claims nobody has checked, blame without proof), words the reader may not know, and numbers that are not among the facts.
- The text for customers can be downloaded as Word after the person in charge has entered their name and pressed “Approve”. A changed text needs a new approval.
- Lines that begin with `#` become headings in Word.
- After “Improve wording with AI” you see whether a date was lost or a number added.
- The reports are in English and follow British law. On the Japanese screen they are in Japanese and follow Japanese law. Each language keeps its own edited text, and an approval counts only for the language in which it was given.

### Deadline

If personal data is involved, the UK GDPR gives you **72 hours after you became aware of the breach** to report it to the ICO. Nights, weekends and holidays count. What you do not know by then can follow later.

Under “What only people know” you say how likely harm to the people concerned is. That judgement is yours, not the program's:

| Your judgement | What the law asks |
|---|---|
| Unlikely | no report, but write the breach and your reasons down |
| Likely | report to the ICO within 72 hours |
| High risk | report to the ICO, and tell the people concerned without undue delay |

This is not legal advice. Rules for particular sectors are not covered.

### Logs

![Logs](img/en/files.png)

- Lines that could not be read and gaps are shown. A gap means that the machine was off, or that records were deleted.
- Logs without a time zone are read as UK time, with summer time. If that is wrong for one file, choose another zone in the table; if it is wrong for all, change it under Settings.
- In CSV files of Windows the program works out whether 09/12 is 9 December or September 12. Check the period in the table if a file covers only one day.
- **Watch a growing log**: give the place of a file on this computer, and new lines are read every five seconds.
- **Check the logins of this PC**: reads 14 days of the Windows records. Works only after a right-click on `Start_LogSentinelAI.bat` → “Run as administrator”.

### Evidence

The original logs, their fingerprints (SHA-256), the timeline and the four reports in one ZIP, for a specialist company or the police. It contains names and addresses of users, so be sure whom you give it to. **Keep the logs on their own machine as well.**

### Savings

An **estimate** that assumes 30 minutes a day for reading logs and 30 to 60 minutes per report. The assumptions can be changed on the page “Savings”.

## When something goes wrong

| Problem | What to do |
|---|---|
| “This is not a kind of log that can be read” | Check the table above. A CSV that was opened and saved again in Excel may not work |
| evtx cannot be read | evtx works on Windows only. Elsewhere save as CSV or XML |
| “No permission” | Open it with “Run as administrator” |
| Times are off by whole hours | Choose the time zone again on the page “Logs” |
| A colleague shows up under “May have got in” | Probably a new place, such as a business trip. Ask them and choose “Judged harmless” |
| Lines look out of order | The clocks of the machines differ. The page says so when it can tell |
| The AI is slow | All findings and reports work without it |

## Where to get help

- **An attack is going on now:** Report Fraud, 0300 123 2040, day and night for organisations in England, Wales and Northern Ireland; in Scotland Police Scotland, 101. [reportfraud.police.uk](https://www.reportfraud.police.uk/) (it replaced Action Fraud in December 2025)
- **Whom do I have to tell?** [Where to report a cyber incident](https://www.gov.uk/report-cyber) on GOV.UK, by the NCSC
- **Personal data is involved:** [Report a breach](https://ico.org.uk/for-organisations/report-a-breach/), ICO
- **You need specialists:** [assured companies for incident response](https://www.ncsc.gov.uk/schemes/cyber-incident-response/find-a-provider), NCSC. If you have cyber insurance, ask your insurer first

## Where the data is

Your logs, the record of what was done and edited texts are in `%LOCALAPPDATA%\GenbaAI\logsentinel`. To remove everything, delete that folder and the extracted folder.

## What it cannot do

- It does not stop attacks and does not disconnect machines.
- It cannot tell when somebody uses a stolen, correct password from the usual place at the usual time.
- What is not in the logs stays unknown. The contents of data sent to a site are normally not logged.
- It does not replace an investigation that determines how far an intruder got.
- It sends nothing to the ICO or the police.
- It can raise a false alarm, and it can overlook an intruder. A person has to look at every incident.
- It has not been tried with the logs of a real company yet. Measurements are in the README.
