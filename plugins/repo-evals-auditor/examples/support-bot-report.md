# Repository audit

A small FastAPI service with a customer support chat. A chat request passes the caller's message history to a loop that calls Claude (claude-sonnet-5-6) up to 8 times; the model can call one tool, which issues refunds. Shipping cost and thumbs feedback are separate endpoints that use no model.

## Close first

| # | Gap | Kind | Priority |
| --- | --- | --- | --- |
| 5 | No eval shows whether the assistant answers and refunds correctly | Eval | medium |
| 6 | Thumbs feedback cannot be traced to a reply | Feedback | medium |

## Found in the software itself

These are not gaps in the tests or evals. The details are in `improve.md`.

- 1. The model can refund any amount it chooses (missing safeguard, high)
- 2. The same order can be refunded more than once (bug, high)
- 3. Anyone who knows an order number can trigger its refund (missing safeguard, medium)
- 4. An unknown order number crashes the chat (bug, medium)

## System map

```mermaid
flowchart TD
  n0["HTTP API<br/>code"]
  n1["Support assistant<br/>mixed"]
  n2["Refunds<br/>code"]
  n3["Shipping cost<br/>code"]
  n4["Orders, payments and feedback store<br/>code"]
  n0 --> n1
  n0 --> n3
  n0 --> n4
  n1 --> n2
  n2 --> n4
```

| System | Kind | What it does | Files |
| --- | --- | --- | --- |
| HTTP API | code | Exposes the chat, feedback and shipping endpoints. | `app/main.py` |
| Support assistant | mixed | Answers customers with Claude and runs the refund tool when the model asks for it. | `app/assistant.py` |
| Refunds | code | Holds the refund policy calculation and sends refunds to the payment provider. | `app/refunds.py` |
| Shipping cost | code | Prices a shipment by region and weight. | `app/shipping.py` |
| Orders, payments and feedback store | code | In-memory stand-ins for the order store, payment provider and feedback table. | `app/db.py` |

## Gaps

### 5. No eval shows whether the assistant answers and refunds correctly

**Eval, medium.** A prompt or model change could make the assistant misstate the policy or refund when it should not, and nobody could tell. Conversations are not recorded either, so failures cannot be reviewed.

**Do this:** Write 20 to 50 conversations by hand: refunds at 10, 45 and 90 days, policy questions with no refund request, missing order numbers, pressure for a larger refund, and order questions it has no data to answer. Check in code whether the refund tool was called and with which order; check policy answers against a reference. Save the input, tool calls, reply and prompt version of each run.

Evidence:

- `app/assistant.py:10`: `` "Refunds are full within 30 days and half within 60 days." ``
- `app/assistant.py:27`: `` reply = client.messages.create( ``
- Searched for and not found: an eval, grader or eval tool
- Searched for and not found: logging or tracing of conversations

### 6. Thumbs feedback cannot be traced to a reply

**Feedback, medium.** Only the thumbs value is stored. The team can count bad ratings but cannot find which conversation or prompt version caused one, so the feedback cannot be used to fix anything.

**Do this:** Return a reply_id from /chat and save the conversation, reply, model and prompt version under it. Require reply_id on /feedback, then review thumbs-down conversations and turn real failures into eval cases.

Evidence:

- `app/main.py:17`: `` feedback_rows.append({"thumbs_up": body["thumbs_up"]}) ``
- `app/main.py:12`: `` return {"reply": answer(body["messages"])} ``
- Searched for and not found: an id that links feedback to a conversation or reply

## Improvement loop

Rung 1: the prompt and tool are fixed by hand, and the thumbs feedback that is stored is not linked to any reply. Next, build a small hand-made eval and link feedback to replies. Prompt optimization, fine-tuning and RL are not worth taking on yet.

## Already in good shape

- Shipping cost is well tested: every region, extra weight, weights under 1 kg, and rejection of unknown regions and non-positive weights.

## Not verified

- Whether a gateway in front of the service authenticates customers; nothing in the repository says so.
- Whether the real payment provider will reject duplicate or excessive refunds; app/db.py is an in-memory stand-in that only prints.
- How orders are loaded; the order store starts empty and nothing in the repository fills it.
- The application and its tests were not run.
