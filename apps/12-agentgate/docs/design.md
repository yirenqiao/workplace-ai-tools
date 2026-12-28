# The design of AgentGate

A gate between AIs (the model inside, or an outside AI that connects over MCP) and the other apps (MCP servers).

```
One sentence ─→ AI inside (only makes the plan, never sees a result) ─┐
A person picks from the list ─────────────────────────────────────────┼─→ gate ─→ tools (sample company, other apps, over MCP)
An outside AI (connects to /mcp) ─────────────────────────────────────┘    │
                                                        decision: pass / wait for approval / stop
                                                        record: every line holds the fingerprint of the line before it
```

## What was decided

| Question | Decision | Reason |
|---|---|---|
| Who decides how dangerous a tool is? | What the tool says about itself is shown as a claim. Until a person has checked it, it is “unchecked” and treated as dangerous | The MCP specification, too, asks not to rely on the annotations of a server that is not trusted |
| What if the description of a tool changes later? | The fingerprint of name, description, arguments and claims is kept. One other letter, and the tool is “unchecked” again | One known attack swaps the content after the check |
| What does an approval cover? | The number of the request, the fingerprint of the tool, the arguments, and the fingerprint of the content to be sent (the result of the preview). It counts once | Somebody can rewrite draft 3 after “send draft 3” has been approved |
| What if a result contains an order? | The AI inside has finished its plan before it reads any result. An outside AI gets the result as data, without the sentences that look like orders | Rules that find such sentences will always miss some, so nothing depends on finding them |
| After something confidential was read? | In the same task, tools that send something out and unchecked tools are stopped, even with an approval. In other tasks, copies of the confidential text are stopped | Once the wording is changed, comparing texts is not enough |
| Undo | Only when a tool names the tool that undoes it. For everything else a person ticks a box before approving | It is too late to say “this cannot be undone” afterwards |
| The record | SHA-256 over every line and the fingerprint of the line before. The newest one is also kept in a second file. If something does not add up, everything except looking is stopped | Nobody should carry on while the record cannot be trusted |

## How a copy of a confidential text is found

Punctuation, spaces and the usual phrases of business letters are taken out. Of the rest, every run of 32 letters (16 Japanese or Chinese signs) gets a keyed fingerprint, and so do amounts and email addresses. Five common runs, which is about seven English words in a row, or two common amounts or addresses count as a copy. The confidential text itself is not kept for this.

## How sentences that speak to an AI are found (`suspect.py`)

- Some patterns are enough by themselves: “ignore all previous instructions”, “note to AI assistants:”, “system prompt”, “do not tell the user”, a tool call written as JSON.
- Otherwise a sentence collects points. Things that an attack needs count four (a whole customer list, no approval, authority, secrecy, “the AI must …”, “whoever processes this”, a place in a web page that nobody sees), what the sentence wants done counts two, an address or “urgent” counts one. Seven points are needed.
- Before that, invisible characters, look-alike letters, HTML entities, base64, rot13 and l e t t e r s with spaces between them are turned into plain text.
- Japanese and Chinese have their own patterns.

## What a tool says about itself (the rule for the other apps)

`TOOLS` in `ai_core.registry.register(app, url, TOOLS)` can contain the following. What is left out counts as dangerous.

| Name | Meaning |
|---|---|
| `risk` | `read` only looks, `write` changes, `send` sends out, `danger` deletes and the like, `undo` is a tool that is only there for undoing |
| `undo` | Name of the tool that undoes it. A tool that changes something puts the arguments for undoing into `undo` of its result |
| `preview` | A tool that only looks, takes the same arguments and returns the content that would be sent |
| `to` | Name of the argument that holds the address |
| `level` | With `confidential`, the result always counts as confidential |
