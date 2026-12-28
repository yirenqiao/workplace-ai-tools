# PulseWatch AI: user guide

## What it is

A program that **notices before your users do** when a web site or an internal system stops. It also lists **what changed before the stop**, puts the most suspicious change first, and shows similar outages from the past with what helped then.

When something stops, the hard part is finding out in a hurry: since when, what was changed, and how did we fix it last time? PulseWatch AI has these three ready.

**What it shows is a guess.** Until a person has checked and pressed “This was the cause”, the screen and the report call it a guess. If no change fits, it says that nothing was found.

The records never leave your PC.

## Starting

### Windows

1. Right-click `PulseWatchAI-windows.zip` and choose “Extract All”.
2. Double-click `Start_PulseWatchAI.bat` in the extracted folder.
3. The browser opens and the first set-up begins.

> If you see “Windows protected your PC”, choose “More info” and “Run anyway”. It appears because this is a personal project without a signature.

Close the black window to end the program. **Nothing is watched while it is closed.**

### First set-up (once)

1. The PC is measured. The result is not sent anywhere.
2. An AI model that suits the PC is suggested. Nothing is downloaded before you press “Download”.
3. **You do not need the AI.** Watching, noticing changes, guessing the cause and writing reports all work with “Start without AI”.

## Try it in five minutes

The online shop of the invented wholesaler Brackenmoor Trading Ltd really runs inside your PC as four small programs, and the buttons really stop them.

1. On **Right now**, wait for “Everything is running” (a few seconds).
2. Press **Fill the disk** on the right. For about ten seconds files really grow.
3. A red frame says “Online shop is returning errors”, with what changed before it stopped.
4. Open it. A new version (2.4.0-1) was released on the way, too, but the **disk** comes first. It does not simply take the last change; it takes the one that fits the error and the effect.
5. Open “… points, in detail” to see every reason for the order.
6. “Similar outages before” shows one from 26 days ago and what helped then.
7. Go back to “Right now” and press **Put it right**. That is recorded as well.
8. Open “Outage report (internal)”. The timeline, the reasons for the guess and what was done are already there.
9. Try **Stop it for no reason** as well. It does not force an answer and says that nothing was found.
10. Look at the older ones under **Outages**: a release a quarter of an hour before the stop that had nothing to do with it, two changes at the same moment, and a broken power supply for which no change is found.

![When it stops](img/en/stopped.png)

## Watching your own systems

1. Press “Remove the sample” in the settings (or keep it).
2. Enter a name and an address under “What is watched”.
3. Press “Try it” to see whether it answers, then save.

| How | For | Example |
|---|---|---|
| Web page or API | pages that people or systems open | `https://www.example.com/` |
| Port (does it open) | databases and the like | `192.0.2.10:5432` |
| Scheduled job (waits for a sign) | nightly backups and the like | open the address shown after saving once at the end of the job |

**Watch only what you run yourself or have permission for.** Anything outside this PC needs a tick to confirm that. The shortest interval is 5 seconds for this PC, 30 for your own network and 60 for anything outside. Only ordinary page views are sent; nothing is changed on the other side.

If you tick “What it depends on”, a web site that stops because of its database is shown as “It started with the database”.

### How changes are noticed

| Change | What you prepare |
|---|---|
| new certificate, end of a certificate | nothing (with https) |
| settings files | enter the place of the file; only files on this PC |
| version, disk, traffic | a status page that answers like this |

```
{"status": "ok", "version": "1.4.2", "disk_used_percent": 63, "requests_per_minute": 120}
```

Values in settings files that look like passwords are never shown, only that they changed.

Write one line under “Changes” about anything it cannot notice (firewall, DNS, accounts, power cuts). **A change that nobody recorded cannot be found.** The line for your release script is at the bottom of the same page.

Write as you always do. These things in a note help the rules most:

| In the note | Example |
|---|---|
| what was changed, and where | “new password for the shop’s login on the product database” |
| when it will count | “takes effect at the next restart”, “new prices from Monday”, “licence runs out on 12 December” |
| a number | “D: 3 GB free”, “three times the usual visitors” |
| what was not touched | “only the wording on the delivery page” |

![Changes](img/en/changes.png)

## The parts

### An outage

![An outage](img/en/cause.png)

- The line is the answer time, the red area the stop, the numbers are the changes.
- “Strong”, “Possible” and “Weak” follow from the points. The points follow fixed rules and are **not a probability**.
- If everything worked again after a change was undone, that counts as a strong hint.
- Press “This was the cause” once you have checked. It will help with the next outage that looks alike. If the cause stands in no record, use “It was something else”.
- One failure is not reported, only several in a row (two at first). The outage begins with the first failure.

### Asking the AI

It gets the same list with numbers and weighs it. Press a number to see the fact behind it. These answers are thrown away: no source, a number that stands nowhere, certainty about something nobody has checked.

**The order above was made without AI.** In our measurements the AI was not clearly better, and it never said that no change fits (see the README). Take it as a second opinion.

### Reports

![Report](img/en/report.png)

- **Outage report (internal)**: summary, impact, timeline, cause (a guess with its reasons), what was done, similar outages, prevention. The Word file has the changes and their points as an appendix.
- **Notice for customers**: since when, what does not work, when the next word comes. No internal names or error texts. The Word file is available after the person in charge has entered a name and pressed “Approve”.
- Both are written in the language of the screen. A text that you have saved keeps its language.
- “[please fill in]” marks what only people know.
- “Before it goes out” points out certainty about an unconfirmed cause, internal addresses, numbers that are not in the record, and more.

### Being told

- A red bar appears on every page while the window is open.
- “Notify me outside this window” adds notifications of the PC (keep the browser open).
- A webhook under “Send alerts to a chat” in the settings sends to Slack and others. Only the name, the time and the kind of problem are sent.

### Savings

An **estimate** from assumptions: 30 minutes to find a cause, 60 for the report, 20 for the notice. You can change them on the “Savings” page. Checking takes time of its own.

## If something is wrong

| Trouble | What to do |
|---|---|
| You are told although nothing stopped | raise “Wait at most” or “Failures to ignore first” |
| Everything seems to stop at once | perhaps only the connection of this PC; the screen says so |
| The cause is always “nothing found” | no changes are recorded: prepare the table above or write them down |
| A certificate error, but the browser opens the page | perhaps a certificate for internal use; only those that this PC trusts are accepted |
| The PC was asleep | that time is shown as “No record”; use a PC that does not sleep |
| The AI is slow | guesses and reports work without it |

## Where the data is

`%LOCALAPPDATA%\GenbaAI\pulsewatch` holds the records, changes, outages and reports. To remove the program, delete this folder and the extracted one.

## What it cannot do

- It repairs nothing, restarts nothing and changes no settings.
- If the PC it runs on stops, the watching stops. Watch important systems from a second place as well.
- A change that nobody recorded is no candidate. Broken parts and lack of memory cannot be seen directly.
- Guesses can be wrong. The measured results are in the README.
- It cannot look at pages behind a login.
- It has not been tried on the systems of a real company yet.
