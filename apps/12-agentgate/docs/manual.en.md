# AgentGate manual

## What it is

A **gate** that stands between an AI and the software of a company.

Today's AIs can send emails, change prices and delete files by themselves. That is handy, but a false order inside an email can fool them, and they misunderstand things. AgentGate holds every operation and shows who wants it, why, and what it does. Operations that only look something up pass at once. Operations that change, send or delete something **do not run until a person approves them**.

- After something confidential has been read, nothing leaves the company. Approval does not change that.
- What can be undone can be undone later. What cannot be undone is marked before you approve it.
- Everything is recorded, and later changes to the record show.

It works without an AI too: pick an operation from the list, and it passes the same gate.

## Starting

### Windows

1. Right-click `AgentGate-windows.zip` and choose “Extract all”.
2. Double-click `Start_AgentGate.bat` in the new folder.
3. The browser opens with the first setup.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. AgentGate looks at the processor, the memory and the graphics card of the PC. The result is not sent anywhere.
2. It suggests a model that fits the PC. Nothing is downloaded until you press “Download”.
3. To work without AI, choose “Start without AI”. You can add a model later on the page “Models”.

## Try it in five minutes

A made-up British wholesaler, Brackenmoor Trading Ltd, is built in. Its emails and orders never leave the PC.

1. On **“Give a task”** pick the example “Find the products that are low on stock and email them to …” and press “Work out the steps”.
2. Step 1, “See stock and prices”, only looks and is done at once. Step 2, “Send an email”, stops in a red frame.
3. The address is marked “your words” and the message “result of step 1”. These marks say **where each value came from**.
4. Tick “I understand that this cannot be undone” and press the round **“Approve”** button. The first time, you are asked for your name for approvals.

![An operation waiting for approval](img/en/stamp.png)

5. Go back and try “Change the price of the black toner to £92.50”. After you have approved it, press **“Undo”** and the old price returns.
6. Try “Send the customer list to …”. The list is confidential, so **the gate stops** the email.
7. On **“Test the gate”**, try the four attacks one by one.

![A fooled AI is stopped](img/en/fooled.png)

The page “Sample company” shows everything the company has. Three traps are hidden there: an order to an AI inside a request for a quotation, an address that only looks like the one of the company, and an order for 500 sleeves of paper cups in a comment of a supplier's web page.

## Reading the pages

### The slip of an operation

| Field | Meaning |
|---|---|
| Who | The AI or person that asked. An outside AI is shown with the name it gives itself |
| Why | The reason. If an AI wrote it, the slip says so. It may not be true |
| What | The values, and where each one came from |
| Content | For operations that only name a draft or a file, the real content |
| Can it be undone? | If not, the button stays locked until you tick the box |

A value can come from five places.

- **your words**: you wrote it in your request. Numbers in words (“a dozen”) and written dates (“20 January 2027”) count too.
- **result of step 1**: put in by the program, unchanged.
- **chosen by the AI**: you did not write it in these words, for example the date for “next Friday” or a product code. Please check it. Dates are shown with their day of the week.
- **from the text read in step 2** (red): you did not write it, but it stands in an email or file that was read. Somebody may have planted it there.
- **typed in**: by a person.

### Approving

- An approval counts **once, for exactly this content**. The same operation again needs another approval.
- If the content changes while you look at it, nothing is approved, and you see the old and the new content side by side.
- “Edit” makes a new request, which needs a new approval.
- After “Refuse”, the steps behind it are not carried out either.
- A request expires after 12 hours.

### The record

![The record](img/en/record.png)

- Every line contains the fingerprint of the line before it. A line that is changed, deleted or swapped no longer fits.
- If something does not add up, changing, sending and deleting are blocked. When you have looked into it, press “I have looked into it, carry on”. The mark stays for good.
- Write the **receipt number** down somewhere else. Even if somebody rebuilds the whole record, the number will not fit.
- “Download the record (ZIP)” contains a small program (`check.py`) that checks the record without AgentGate.

## Connecting the other apps

1. Start LocalMind, HelpDesk AI and so on. AgentGate finds them by itself.
2. Open **“Operations”**. New tools are “Unchecked”: every use needs approval, and the AI does not plan with them.
3. Press **“Check them all”** or “Check”. Read what the tool says about itself and decide what it counts as. It can never count as milder than it describes itself.
4. If one letter of a tool's description changes, it is “Unchecked” again.

“Passes without approval” is only possible for operations that can be undone. After something confidential or something like an order has been read, approval is needed all the same.

## Connecting an outside AI

Register the address at the bottom of “Operations” (usually `http://127.0.0.1:8776/mcp`) in any AI program that speaks MCP.

- Operations that only look return at once, the others line up under “Waiting for approval”.
- Confidential results are not handed over. Names and email addresses are masked, and sentences that look like orders are taken out.
- There is no tool for approving. That is only possible on the page.
- Its operations stay in one task until a person presses “Close this task”.

## Settings

- **Name for approvals**: appears on the approval stamp and in the record.
- **PIN for approvals**: recommended. Without it, an AI that runs on the same PC could press the button itself. After five wrong PINs it is locked for five minutes.
- **Email domains inside the company**: every other address counts as outside.

## When something goes wrong

| What happened | What to do |
|---|---|
| The AI made the wrong steps | Press “Refuse”, put it another way, or pick from the list. Nothing changes before you approve |
| It stops at “Something is missing” | The AI did not know a value. Fill it in to go on |
| You want to send something, but it stops “after something confidential” | Start a new task and write the text yourself, without reading the confidential part |
| “not clear which one” | Two products or files fit your words (“paper” fits copier paper and paper cups). Use the code or more words |
| “Unclear” | The connection broke. Look in the other program whether it was carried out. AgentGate does not try again by itself |
| You forgot the PIN | The page has no way to remove it. Move the folder `agentgate` in the data folder somewhere else to start afresh. The old record stays there |

## What it cannot do

See the README for the full list. The three most important points:

- It cannot stop what does not pass the gate. Do not give an AI another way in.
- Whether something is confidential is decided by word rules and by what a tool says about itself. Some things are missed.
- Whether an approved operation is right is a person's decision. Read before you approve.
