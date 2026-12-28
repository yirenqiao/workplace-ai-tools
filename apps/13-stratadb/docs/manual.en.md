# StrataDB, a memory for AI: manual

## What it is

It remembers the answers of an AI. When the same question comes again, it gives the remembered answer and does not ask the AI. A company that uses a commercial API pays and waits less.

What matters most is **never to give a wrong old answer**. A question with another number, date or name, a question after a document has changed, a question from somebody who may not read the document: none of them gets the old answer.

Remembered answers are kept only on this computer. A question goes to a commercial API only if you choose that in the settings.

## Starting

### Windows

1. Right-click `StrataDB-windows.zip` and choose “Extract all”.
2. Double-click `Start_StrataDB.bat` in the extracted folder.
3. The browser opens and the first set-up begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because the program was made by one person and is not signed.

To quit, close the black window.

### First set-up (once)

1. It checks what your computer can do. The result is not sent anywhere.
2. It recommends an AI model that fits. Nothing is downloaded until you press “Download”.
3. You can also start without AI. Then only **the very same question** gets its remembered answer.

To find questions that are worded differently, download a small model (0.3 GB) under Settings, “Search by meaning”.

## Try it in five minutes

Documents and one month of records of an invented company, Brackenmoor Trading, are included.

1. Open **Saved this month**. It shows the API costs saved in the last month (an estimate). “See how this is calculated” shows the number of uses, the tokens, the prices and the formula.
2. Open **Ask** and press **Only worded differently**. “How much may a hotel cost when I travel for work?” gets the answer of 12 days ago to “What is the limit for hotel costs on a business trip?”. (This one needs the small search model, see above.)
3. Press **Alike, but about something else**. The question is about hotels abroad, the remembered answer is about the UK, so it is not shown. The words that differ are marked, and you are asked. “Another question” asks the AI.
4. Press **“This month”, asked last month**. The answer then was “the 25th”. The words are the same, but the month is not, so the old answer is not used.
5. Press **Confidential: asked by HR**, then **Confidential: asked by another member of staff**. It is the same question, but only HR may read the document behind the answer. The other person does not even learn that there is an answer.

![Only worded differently](img/en/hit.png)

## Reading a remembered answer

| What it says | What it means |
|---|---|
| Answered on | When the AI made the answer |
| Question then | The question of that day. Check here whether it means the same as yours |
| Saved (estimate) | What asking the API again would have cost |
| Sources | The passages the answer came from |

**Do not use this, ask again** asks the AI once more. The new answer takes the place of the old one, and the use no longer counts as saved.

**This helped** records the waiting time you avoided (assumed: half a minute) under “Time saved”.

### “Are you asking the same thing?”

![Checking a similar question](img/en/near.png)

Only a few words differ. If the marked words could change the answer, choose **Another question**. When in doubt, that is the safe choice too. “The same question” teaches the program this one wording and nothing else.

## Answers that were held back

![Held back](img/en/held.png)

Below “Saved this month” you see why an answer was not used although it looked alike: another number, the day has changed, the document has changed, no right to see it, and so on. The words of confidential questions are not recorded.

## Using it in your company

1. Press “Remove the sample” under Settings.
2. Under **Documents** press “Add a document” and enter a name and the text. A line that begins with “## ” is a heading.
3. Choose who may read it. A document for “HR only” is treated as confidential.

When you change a document and save it, all answers made from it go out of use. Before you save, you see how many.

![Changing a document](img/en/docs.png)

### Connecting other apps

Under “Connect and prices” tick “Use” for LocalMind, HelpDesk AI, ShiruBase, MacroRescue or AnswerLantern. While StrataDB is running, these apps use remembered answers too. All of them are off at first.

| Choice | What it means |
|---|---|
| Use | Answers of this app are remembered and given again |
| Share answers | Only when two apps both have this on do they use each other's answers, and only those made from the same documents under the same conditions |
| Keep confidential | When off, confidential answers are not kept. Even when on, they never go to another app |

### Setting the prices

![Connect and prices](img/en/connect.png)

- The prices are in US dollars. One dollar is assumed to be £0.75. Please enter the rate of the day. The currency itself is chosen under “Time saved”.
- For a model that is not in the table, or when your contract has another price, use “Enter a price”. Your price comes first.
- Answers are kept for 90 days at first.

## When something goes wrong

| Problem | What to do |
|---|---|
| The amount does not grow | Answers of the local model cost no API money, so they count as 0. If you use a commercial API, check that its price is under “Connect and prices” |
| A question in other words does not find the old answer | Check that “Search by meaning” is installed under Settings. Even then, a question that is not certainly the same goes to the AI |
| “This answer was not remembered” | It did not pass the check of sources and numbers. Forgetting it is safer |
| “The spare engine is used” | The Rust engine is not there. Everything works the same |
| It does not start | Only one can run at a time. Close the black window that is open already |
| Is the data still fine? | Press “Check for damage” under Settings. “Make a backup” works while you use the program |

## Where the data is

Answers, documents and records are in `%LOCALAPPDATA%\GenbaAI\stratadb`. To remove the program, delete this folder and the extracted folder.

## What it cannot do

- Mistakes do not go down to zero. When measured, 0.3% of the questions that needed another answer got an old one. Look at the sources and the day before an important decision.
- Questions that are worded very differently are mostly not recognised and go to the AI.
- Follow-up questions in a conversation are not remembered.
- The amount saved is an estimate and will not equal your bill.
- There is no login. “Ask as” is only a choice on the screen.
- Remembered answers are not encrypted.
