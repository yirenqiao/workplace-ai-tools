# LocalMind user guide

## What it is

Ask questions about your company documents in plain words.
Every answer names its sources, and a program checks whether each number is really in the documents.
With the initial settings, neither documents nor questions leave this PC.

## Starting it

### Windows

1. Right-click `LocalMind-windows.zip` and choose “Extract All”.
2. Double-click `Start_LocalMind.bat` in the extracted folder.
3. Your browser opens and the first setup begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The app looks at your PC. The result is not sent anywhere.
2. It suggests a model (the AI itself) that fits your PC. Nothing is downloaded until you press “Download”.
3. After the download, the model solves ten short office tasks so that you can see its accuracy and speed.

![Suggested model](img/en/recommend.png)

If you do not want a model, choose “Start without AI”. Search and the checks of totals and deadlines work without AI.

## Try it in five minutes

Six sample documents are included: a travel policy, instructions for expenses, a guide to working from home, the minutes of a meeting, a memo on trading terms and a sales forecast. The company and its people are made up.

1. Open “Ask” and press “How much can I spend on a hotel in London?”.
2. Press the number after the answer to open the sentence it is based on.
3. If it helped, press “This helped”. Five minutes are added to “Savings”.
4. Press “Is there a dress code?”. The documents do not say, so the answer is “Not found”.
5. Open “Night analysis” and press “Analyse now”. In the samples, two documents give different limits for a hotel and different deadlines for a claim, the total of the forecast is wrong, and at least one task is overdue.

![Answer with sources](img/en/answer.png)

## Features

### Ask

- Above each answer you see where it was processed (in-house or an external API), the model and the sensitivity. “Why” explains the decision.
- You can ask a second question that builds on the first, for example “And in Leeds?”.
- You can ask in another language than the documents. The model on this PC then translates the question into search words.
- A green box means that sources and numbers were checked. When a red box appears, read the source before you use the answer.
- Clear “Answer from my documents” to draft emails and the like. These answers have no sources.

### Documents

- You can add Word, Excel, PDF, CSV and text files up to 30 MB each.
- The app suggests how sensitive a document is (public, internal, confidential). Correct it in the list when it is wrong. A document with names of people counts as confidential.
- Press a document name to see the text that was read.

![Documents](img/en/docs.png)

### Night analysis

A larger model than the daytime one reads all documents. In the morning you get a report with:

- contradictions between documents, with both original sentences side by side
- wrong totals in tables (added up again by a program)
- overdue tasks and tasks due within seven days. The program reads them from lists, from “Action:” lines, from tables with a column such as “Due” and from sentences such as “Aisha to send the list by 8 January”. It needs a calendar date: “by Friday” is not read. If the text says in unusual words that a task is done, it is still listed.
- the key points of each document

The model can report two sentences that do not contradict each other. Read both before you change a document.

Tick “Analyse every day at a fixed time” to start it automatically. The PC and LocalMind must be running at that time.

![Morning report](img/en/report.png)

An interrupted run can be continued from the list. When you have checked the report, press “I have checked this”.

### Models

- Shows your PC, the suggested model and the installed models.
- “Run the check” measures accuracy and speed again with ten short office tasks.

### Savings

Only answers and reports that a person marked as helpful or checked are counted. Using the app alone adds nothing. The amount is an estimate; set the hourly cost, the currency and the minutes to match your company.

### Usage log

Shows when, for what and where text was processed. Questions and documents themselves are not recorded.

## AI settings

Choose one of three in “Settings”.

| Choice | What happens |
|---|---|
| In-house only (initial setting) | Only the model on this PC is used |
| Split by sensitivity | Confidential text stays on this PC, other text may use a commercial API |
| Do not use AI | Only search, totals and deadlines |

### Using a commercial API

1. Choose “Split by sensitivity”.
2. Choose the service and paste the API key of your company. The provider bills your company.
3. Choose a model with “Choose from the list”.
4. Before anything is sent, the exact text is shown. It is sent only after you press “Send this”.

Confidential documents and text with personal data are never sent outside, whatever you choose. “Never send anything outside” switches commercial APIs off completely.

![Settings](img/en/settings.png)

### Using it from other software

- OpenAI-compatible interface: `http://127.0.0.1:8765/v1`
- MCP: `http://127.0.0.1:8765/mcp` (confidential documents are not offered)

## Where data is stored, and backup

Documents, reports, logs and models are in this folder. It is also shown at the bottom of “Settings”.

```
%LOCALAPPDATA%\GenbaAI
```

- Backup: quit LocalMind and copy the folder. You can leave out `models`, which is large.
- Restore: put the copied folder back in the same place.
- Remove: delete this folder and the extracted folder. If you saved an API key, press “Delete key” in “Settings” first.

## When something goes wrong

| Message or symptom | What to do |
|---|---|
| The browser does not open | Open `http://127.0.0.1:8765/` |
| Port 8765 is used by another program | Start with another number: `Start_LocalMind.bat --port 9765` |
| “Not enough disk space” | Free the amount shown and press “Try again” |
| “There is no internet connection” | Check the connection and press “Try again”. The download continues where it stopped |
| “The Microsoft Visual C++ runtime is missing or too old” | Install it from the address shown and try again |
| “There is not enough free memory…” | Close other programs or choose a lighter model |
| “The API key is wrong…” | Save the key again in “Settings”. Meanwhile the local model answers |
| Answers are slow | Press “Run the check” on “Models” and use a lighter model |
| “No text was found” for a PDF | Scanned PDFs cannot be read. Use a file that contains text |

## What it cannot do

- Answers are not always right. The number check only tells whether a number is in the documents. If the model picks the wrong one of two real numbers, the check does not notice. Read the source before an important decision.
- Personal data and confidentiality are judged by fixed rules. Unusual names and indirect wording can be missed. Set documents that must stay in-house to “Confidential” by hand.
- Scanned PDFs, pictures and handwriting cannot be read.
- Only the eight most similar pairs of passages are compared, not every combination.
- There is no login or permission management. One person uses it on one PC.
- Night analysis does not run while the PC is off or asleep.
- It has been tested on Linux and on Wine under Linux. On a real Windows, it is started once before each release; longer use there has not been tested.
