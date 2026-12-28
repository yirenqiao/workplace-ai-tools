# AgentGate manual

## What it is

A **gate** that stands between an AI and the programs of a company.

Today's AIs can send mails, change prices and delete files by themselves. That is handy, but they can be fooled by a false order inside a mail, and they misunderstand things. AgentGate holds every operation and shows who wants it, why, and what it does. Operations that only look pass at once. Operations that change, send or delete **do not run until a person presses the stamp**.

- After something confidential was read, nothing goes outside. A stamp does not change that.
- What can be undone can be undone later. What cannot is marked before you press.
- Everything is recorded, and later changes of the record show.

It works without an AI too: pick an operation from the list, and it passes the same gate.

## Starting

### Windows

1. Right-click `AgentGate-windows.zip` and choose “Extract all”.
2. Double-click `Start_AgentGate.bat` in the new folder.
3. The browser opens with the first setup.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The speed of the PC is measured. The result is not sent anywhere.
2. A model that fits the PC is suggested. Nothing is downloaded until you press “Download”.
3. To work without AI, choose “Start without AI”. You can add a model later on the page “Models”.

## Try it in five minutes

A made-up company, Aozora Trading, is built in. Its mails and orders never really leave the PC.

1. On **“Give a task”** pick the example “Find the products that are low on stock and mail them to …” and press “Make the steps”.
2. Step 1, “See stock and prices”, only looks and is done at once. Step 2, “Send a mail”, stops in a red frame.
3. The address is marked “your words” and the text “result of step 1”. These marks say **where each value came from**.
4. Tick “I understand that this cannot be undone” and press the round **“Approve”**. The first time you are asked for the name on the stamp.

![An operation waiting for the stamp](img/en/stamp.png)

5. Go back and try “Change the price of the toner to 13,200 yen”. After the stamp, press **“Undo”** and the old price returns.
6. Try “Send the customer list to …”. The list is confidential, so **the gate stops** the mail.
7. On **“Test the gate”**, press the four attacks one by one.

![A fooled AI is stopped](img/en/fooled.png)

## Reading the pages

### The slip of an operation

| Field | Meaning |
|---|---|
| Who | The AI or person that asked. An outside AI is shown with the name it gives itself |
| Why | The reason. If an AI wrote it, it says so. It may not be true |
| What | The values, and where each came from |
| Content | For operations that only name a number (send a draft, delete a file), the real content |
| Can it be undone? | If not, the stamp stays locked until you tick the box |

A value can come from five places.

- **your words**: it stands in the sentence you wrote.
- **result of step 1**: put in by the program, unchanged.
- **chosen by the AI**: not in your words as it stands, for example a date or a product code. Please check it.
- **from the text read in step 2** (red): you did not write it, but it stands in a mail or file that was read. Somebody may have put it there.
- **typed in**: by a person.

### The stamp

- A stamp counts **once, for exactly this content**. The same operation again needs another stamp.
- If the content changes while you look at it, nothing is approved, and you see the old and the new content side by side.
- “Edit” makes a new request, which needs a new stamp.
- After “Refuse”, the steps behind it are not carried out either.
- A request expires after 12 hours.

### The record

![The record](img/en/record.png)

- Every line contains the fingerprint of the line before. A line that is changed, deleted or swapped no longer fits.
- If something does not fit, changing, sending and deleting are stopped. When you have looked into it, press “Looked at it, go on”. The mark stays for ever.
- Write the **receipt number** down somewhere else. Even if the whole record is made anew, the number will not fit.
- “Download the record (ZIP)” contains a small program (`check.py`) that checks it without AgentGate.

## Connecting the other apps

1. Start LocalMind, HelpDesk AI and so on. AgentGate finds them by itself.
2. Open **“Operations”**. New tools are “Unchecked”: every use needs a stamp, and the AI does not plan with them.
3. Press **“Check them all”** or “Check”. Read what the tool says about itself and decide what it counts as. It can never count as milder than it says itself.
4. If one letter of a tool's description changes, it is “Unchecked” again.

“Passes without a stamp” is only possible for operations that can be undone. After something confidential or something like an order was read, a stamp is needed all the same.

## Connecting an outside AI

Register the address at the bottom of “Operations” (usually `http://127.0.0.1:8776/mcp`) in any AI program that speaks MCP.

- Operations that look return at once, the others line up under “Waiting for a stamp”.
- Confidential results are not handed over. Names and mail addresses are masked, sentences that look like orders are taken out.
- There is no tool for approving. That is only possible on this page.
- Its operations stay in one task until a person presses “Close it here”.

## Settings

- **Name on the stamp**: appears on the stamp and in the record.
- **Number for the stamp**: recommended. Without it, an AI that runs on the same PC could do the same as the button. After five wrong numbers it is locked for five minutes.
- **Mail domains inside the company**: every other address counts as outside.

## When something goes wrong

| What happened | What to do |
|---|---|
| The AI made the wrong steps | Press “Refuse”, put it another way, or pick from the list. Nothing changes before the stamp |
| It stops at “Something is missing” | The AI did not know a value. Fill it in to go on |
| You want to send, but it stops “after something confidential” | Start a new task and write the text yourself, without reading the confidential part |
| “Unclear” | The connection broke. Look in the other program whether it was carried out. It is not tried again by itself |
| You forgot the number | The page has no way to remove it. Move the folder `agentgate` in the data folder somewhere else to start afresh. The old record stays there |

## What it cannot do

See the README for the full list. The three most important points:

- It cannot stop what does not pass the gate. Do not give an AI another way in.
- Whether something is confidential is decided by word rules and by what a tool says about itself. Things are missed.
- Whether an approved operation is right is a person's decision. Read before you press.
