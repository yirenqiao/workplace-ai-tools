# HelpDesk AI user guide

## What it is

A help desk for everyday problems at work. What the manuals cover is answered at once, with sources.
Everything else goes to the people of the help desk, and their reply becomes the next manual. Every answer makes the next question unnecessary.
In an emergency, such as a lost phone, a strange e-mail or smoke from a power supply, AI does not answer: you see at once whom to call.

## Start

### Windows

1. Right-click `HelpDeskAI-windows.zip` and choose “Extract All”.
2. Double-click `Start_HelpDeskAI.bat` in the extracted folder.
3. The browser opens and the first setup begins.

> If you see “Windows protected your PC”, choose “More info” → “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. Your PC is examined. The result is not sent anywhere.
2. A model (the AI itself) that fits your PC is suggested. Nothing is downloaded before you press “Download”. A model that you installed in LocalMind can be used as it is.
3. If you do not want a model, choose “Start without AI”.

## Try it in 5 minutes

It comes with eight weeks of questions at Brackenmoor Trading Ltd, a made-up British wholesaler.

1. Under “Ask for help”, press “I can't connect to the VPN from home”. You get numbered steps from the manual. If they helped, press “This solved it”.
2. Press “I've left my work phone on the train”. AI does not answer. You see a phone number and what to do, and a red bar tells the help desk.
3. Open “Fewer questions”. The question about the microphone in Teams came six times, and there is no manual. Press “Draft a manual”.
4. A draft is made from the six replies. Compare it with the originals on the right and press “Publish”.
5. Go back to “Ask for help” and enter “In online meetings they can't hear my microphone”. This time the new manual answers.

![An answer with its source](img/en/answer.png)

## Functions

### Ask for help (staff)

- The first step is always to check whether it is an emergency.
- While the AI is reading, the closest manual is shown as it is, so nobody has to wait.
- A green box means that sources, numbers and sentences were checked against the manual. When you see a red box, please read the source.
- If it does not help, press “Send it to the help desk”. You can add details.

### Emergencies

In these nine cases AI does not answer. The contact and what to do are shown, in words written by people.

| Kind | Example |
|---|---|
| Lost or stolen | A phone, a pass, a key or papers are missing |
| Suspicious message, call or site | A strange e-mail arrived, a link was clicked, a caller wanted a code |
| Virus, or somebody controls the PC | A ransom note, a warning page that does not close, a “support” caller on the PC |
| Sent to the wrong person, data leak | A customer list to the wrong address, a salary folder that everybody can open |
| Sign-in that was not you | An approval request out of nowhere |
| Many people cannot work | The network of a whole floor is down |
| Payment fraud | Changed bank details by e-mail, a “director” who wants gift cards |
| Smoke, fire, electricity, water | Smoke from the UPS, water on the server cabinet |
| Stranger or break-in | Somebody unknown in the server room, a forced lock |

There are two checks: fixed rules, and the model on this PC. If either one says emergency, the contact is shown. The model cannot overrule the rules. If it is wrong, press “It is not an emergency, find an answer”.

![An emergency](img/en/alarm.png)

### Inbox (help desk)

- Only questions that the manuals could not answer arrive here. Emergencies are on top.
- Each question shows similar replies from before and manuals that may help.
- An emergency shows what comes after the call as well, for example when the Information Commission (ICO) has to be told (72 hours) and where phishing and fraud are reported.
- “Let AI write a draft” drafts a reply from the manuals and the earlier replies. A person sends it.
- After replying, press “Draft a manual”.

![Inbox](img/en/ticket.png)

### Manuals

- Staff are answered from published manuals only, never from drafts.
- Names, phone numbers and passwords are hidden before a draft is made. Lines or numbers that are not in the original replies are pointed out in a yellow box.
- After publishing, the original questions are searched again to test whether this manual is found.
- Earlier versions are kept and can be brought back.
- “Import files” takes the manuals you already have (Word, PDF, Excel, text). “Export all” gets everything out again.

![Draft of a manual](img/en/draft.png)

### Fewer questions

- The share of questions solved without the help desk, week by week.
- Questions that keep coming without a manual, most frequent first.
- Whether one person writes most of the replies.
- Manuals that nobody has checked for 180 days, and those that did not help. In the sample, the printing manual is overdue.

![Fewer questions](img/en/insight.png)

### Emergency contacts

The numbers it comes with are made up (999 and 101 are real). **Replace them with your own before you use it.** You can also change the advice and add words that always mean an emergency.
The advice fits the United Kingdom. It was written in our own words after public pages of the National Cyber Security Centre, GOV.UK, the Health and Safety Executive and legislation.gov.uk, read on 28 December 2026. Every card links to its pages. It is general advice, not legal advice.

### Savings

Only questions marked as solved, replies written from a draft and manuals published from a draft are counted. The amounts are estimates. Please set the minutes and the hourly cost for your company.

## AI settings

Choose one of three in “Settings”.

| Choice | What happens |
|---|---|
| In-house only (default) | Only the model on this PC is used |
| Split by sensitivity | Confidential text stays here, the rest goes to a commercial API |
| Do not use AI | Only the search in the manuals and the fixed emergency rules |

Whatever you choose, these never leave the PC:

- Emergencies (AI does not answer them. When the model raised the alarm, only the model on this PC has read the text)
- Sorting questions and drafting manuals
- Questions in which personal data or a password was found

**Without AI, more emergencies are missed**, because only the rules look for them. Tell people to call, not to write, when something is lost or a message looks strange.

## Where data is stored, and backup

Questions, manuals, logs and models are in this folder. It is also shown at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI
```

- Backup: quit HelpDesk AI and copy the folder. Models are large, so you may leave out `models`.
- Remove the sample: press “Remove the sample” in “Settings”. What you added yourself stays.
- Start over: press “Clear everything and start over”. Only the sample remains, so you can try it again and again.
- Remove everything: delete this folder and the extracted folder.

## When something goes wrong

| Message or problem | What to do |
|---|---|
| The browser does not open | Open `http://127.0.0.1:8766/` |
| Port 8766 is used by another program | Start with another number: `Start_HelpDeskAI.bat --port 9766` |
| “Somebody changed this in the meantime” | Open the page again, look at the latest version and repeat |
| A manual exists but is not found | Add the words people use to the part “When to use this” of the manual |
| Answers are slow | Press “Run the check” under “Models” and use a smaller model |
| The Microsoft Visual C++ runtime is missing or too old | Install it from the address shown and try again |
| Not enough free memory | Close other programs, or quit LocalMind |

## What it cannot do

- It cannot recognise every emergency. In an emergency, call first.
- There is no sign-in and no access control. This version is for trying it on one PC; you choose a name on the screen.
- The help desk is told on this screen only, not by e-mail or chat.
- The check looks at whether the words are in the manual. An answer that uses the right words with the wrong meaning is not caught.
- If the original reply was wrong, the draft is wrong as well. A person has to check it before publishing.
- Pictures in imported manuals are not taken over.
- It was tested on Linux and with Wine on Linux. On a real Windows, it is started once before each release; longer use there has not been tested.
