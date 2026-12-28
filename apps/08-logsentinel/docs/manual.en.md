# LogSentinel AI manual

## What it is

It reads the logs of web sites, servers, Windows and VPN gateways and tells you **whether an attack got through**.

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

One week of logs of the invented company “みなと台精工” is included.

1. Open **Today's watch**. Of 8,576 lines, only two things need a look now. Attacks from 117 addresses are under “Arrived, did not get through”.
2. Open **A password was guessed**. From 1:32 on 9 December, 87 passwords were tried; at 2:07 the training account “kensyu” opened.
3. Read “What happened” from the top: the customer list in the shared folder was opened, files were packed, a new administrator was made, 1.9 GB went out, and in the end the log was cleared. Two logs, VPN and Windows, became one story.
4. Press the blue **line 120**. It shows that line of the original log.
5. Under “What to do now” press **Done** next to “Take the machine off the network”.
6. Under “What only people know” enter 2026-12-09 08:15 as the time it was noticed and “Yes” for personal data. The **deadlines** appear.
7. Open **For the boss** and **For customers**: the same facts in words for each reader. Add “FILESV01 に入られました。漏えいはありません。” to the text for customers and save: the check stops it.

![One incident](img/en/incident.png)

## Using it in your company

1. Press “Remove the sample” under Settings and fill in “Your company”.
2. Drop files on the page “Logs”. The more you put in together, the more connections show.

| Machine | Which file |
|---|---|
| Web site (Apache) | `/var/log/apache2/access.log`, `/var/log/httpd/access_log` |
| Web site (nginx) | `/var/log/nginx/access.log` |
| Web site (IIS) | `u_ex….log` in `C:\inetpub\logs\LogFiles` |
| Linux logins | `/var/log/auth.log`, `/var/log/secure` |
| Windows logins | Event Viewer → Windows Logs → Security → “Save All Events As”. evtx is best; XML and CSV (Japanese or English texts) work too |
| VPN (FortiGate) | event and traffic logs downloaded under “Log & Report” |
| VPN (OpenVPN) | `openvpn.log` |

With a rented server, the control panel offers the access log for download. `.gz` files can be dropped as they are.

> Old logs vanish by themselves. If something seems wrong, copy the logs first.

## Functions

### Today's watch

![Today's watch](img/en/today.png)

- **Look now**: got in, perhaps got in, taken.
- **Keep an eye on**: no success can be shown, but something reacted, for example the server stumbled.
- **Arrived, did not get through**: the daily attacks, grouped by kind.
- “Looked at and found harmless” holds typing errors of staff and the like, so you can see why there was no alarm.
- “I have looked at today's result” keeps a record of when a person looked and what the result was.

### One incident

- The large red dot marks the first success, small red dots especially grave deeds.
- “Explain with AI” puts one line into plain words. It has no part in the finding.
- If it was a check of your own or the work of a contractor, choose “This address belongs to our people” or set the state to “Judged harmless”.
- “Some of what was opened sounds like data about people” is a hint from file names. A person has to look at the contents.

### What to do now

The order follows the guide of IPA and the notes on the common form of the Japanese government. Three points are easy to get wrong in a hurry.

- **Do not switch off, do not restart.** Traces in the memory would be lost.
- **Pull the network cable, switch Wi-Fi off.** Leave the power on.
- **Full virus scans and updates come later.** They overwrite traces.

“Done” keeps the time, which goes into the reports.

### Reports

![Checking the text for customers](img/en/customer.png)

The reports are written in Japanese.

| For | Contents |
|---|---|
| Engineers | reasons, timeline with file and line, addresses to look for, fingerprints of the logs |
| The boss | what happened in one sentence, effects, what is not known yet, what to decide, deadlines |
| Customers | what happened, whether data was seen, requests, contact. No machine names, no IP addresses |
| Draft for the common form | the items of the government's common form for cyber incidents (usable since October 2026), to be copied into the official Excel file |

- “Check before sending” points out what must not be written (names of machines and accounts, claims nobody has checked, culprits without proof), words the reader may not know, and numbers that are not among the facts.
- The text for customers can be downloaded as Word after the person in charge has entered their name and pressed “Approve”. A changed text needs a new approval.
- After “Polish with AI” you see whether a date was lost or a number added.

### Deadlines

Under the Japanese Act on the Protection of Personal Information, a leak of personal data through unlawful access, or the danger of one, has to be reported to the commission: a first report within about 3 to 5 days, the full one within 60 days. **The day on which any department learned of it is day one.** Public holidays are not part of the calculation.

### Logs

![Logs](img/en/files.png)

- Lines that could not be read and gaps are shown. A gap means that the machine was off, or that records were deleted.
- Logs without a time zone are read as Japan time. Choose another zone if that is wrong.
- **Watch a growing log**: give the place of a file on this computer, and new lines are read every five seconds.
- **Check the logins of this PC**: reads 14 days of the Windows records. Works only after a right-click on `Start_LogSentinelAI.bat` → “Run as administrator”.

### Evidence

The original logs, their fingerprints (SHA-256), the timeline and the four reports in one ZIP, for an expert company or the police. It contains names and addresses of users, so be sure whom you give it to. **Keep the logs on their own machine as well.**

### Savings

An **estimate** that assumes 30 minutes a day for reading logs and 30 to 60 minutes per report. The assumptions can be changed on the page “Savings”.

## When something goes wrong

| Problem | What to do |
|---|---|
| “This is not a kind of log that can be read” | Check the table above. A CSV that was opened and saved again in Excel may not work |
| evtx cannot be read | evtx works on Windows only. Elsewhere save as CSV or XML |
| “No permission” | Open it with “Run as administrator” |
| Times are off by nine hours | Choose the time zone again on the page “Logs” |
| A colleague shows up under “Perhaps got in” | Probably a new place, such as a business trip. Ask them and choose “Judged harmless” |
| Lines look out of order | The clocks of the machines differ. The page says so when it can tell |
| The AI is slow | All findings and reports work without it |

## Where to ask (in Japanese)

- [IPA security consultation](https://www.ipa.go.jp/security/support/soudan.html)
- [National Police Agency, cyber cases](https://www.npa.go.jp/bureau/cyber/soudan.html)
- [JPCERT/CC](https://www.jpcert.or.jp/form/)
- [JNSA list of emergency response companies](https://www.jnsa.org/emergency_response/)
- [Personal Information Protection Commission, reporting leaks](https://www.ppc.go.jp/personalinfo/legal/leakAction)

## Where the data is

Your logs, the record of what was done and edited texts are in `%LOCALAPPDATA%\GenbaAI\logsentinel`. To remove everything, delete that folder and the extracted folder.

## What it cannot do

- It does not stop attacks and does not disconnect machines.
- It cannot tell when somebody uses a stolen, correct password from the usual place at the usual time.
- What is not in the logs stays unknown. The contents of data sent to a site are normally not logged.
- It does not replace an investigation that determines how far an intruder got.
- It sends nothing to the commission or the police.
- It has not been tried with the logs of a real company yet. Measurements are in the README.
