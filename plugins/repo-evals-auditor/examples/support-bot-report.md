# Repository audit

A small FastAPI service with a customer support chat. A chat request passes the caller's message history to a loop that calls Claude (claude-sonnet-5-6) up to 8 times; the model can call one tool, which issues refunds. Shipping cost and thumbs feedback are separate endpoints that use no model.

## Fix first

| # | Finding | Kind | Severity |
| --- | --- | --- | --- |
| 1 | The model can refund any amount it chooses | Guardrail | high |
| 2 | The same order can be refunded more than once | Test | high |
| 3 | Anyone who knows an order number can trigger its refund | Guardrail | medium |
| 4 | An unknown order number crashes the chat | Test | medium |
| 5 | No eval shows whether the assistant answers and refunds correctly | Eval | medium |
| 6 | Thumbs feedback cannot be traced to a reply | Feedback | medium |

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

## Findings

### 1. The model can refund any amount it chooses

**Guardrail, high.** The refund tool pays whatever amount the model sends, with no check against the order total or the 30 and 60 day rules. The policy function calculate_refund is never called, and the model has no tool to look up totals or delivery dates, so a persuasive customer or a wrong guess can pay out too much.

**Do this:** Remove amount from the tool schema. In issue_refund, compute it with calculate_refund(order, today) and refuse when it is 0. Test days 30, 31, 60 and 61, and test that a requested amount cannot change the payout.

Evidence:

- `app/assistant.py:18`: `` "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"}}, ``
- `app/assistant.py:36`: `` output = issue_refund(**block.input) ``
- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- Searched for and not found: any call to calculate_refund outside its definition
- Searched for and not found: a test that mentions refunds

### 2. The same order can be refunded more than once

**Test, high.** issue_refund marks an order as refunded but never reads that mark before paying. If the customer asks again, resends a request, or the model calls the tool twice, the payment is sent again.

**Do this:** In issue_refund, return an 'already refunded' message before the payment call when order['refunded'] is set. Test that two calls for one order produce exactly one payment. With the real store, make the check atomic and send an idempotency key.

Evidence:

- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- `app/refunds.py:19`: `` order["refunded"] = True ``
- Searched for and not found: code that reads the refunded mark, or an idempotency key
- Searched for and not found: a test that mentions refunds

### 3. Anyone who knows an order number can trigger its refund

**Guardrail, medium.** The chat endpoint does not know who the caller is, and the refund tool accepts any order id. Someone could trigger a refund on a stranger's order. The money goes back to that order's original payment, so the caller does not gain, but the business can still lose the sale.

**Do this:** Identify the customer on /chat from a verified session, pass that id to issue_refund from the server rather than the model, and refuse orders that belong to someone else. Test with one customer asking to refund another's order.

Evidence:

- `app/main.py:12`: `` return {"reply": answer(body["messages"])} ``
- `app/refunds.py:17`: `` order = orders.get(order_id) ``
- Searched for and not found: authentication, a session or a customer id

### 4. An unknown order number crashes the chat

**Test, medium.** A mistyped or invented order id makes the lookup return None, and the next line fails. Nothing catches the error, so the customer gets a server error instead of being asked to check the number.

**Do this:** Return a clear 'order not found' tool result so the model can ask again. Test answer() with a fake Anthropic client that requests a missing order, then replies with text.

Evidence:

- `app/refunds.py:17`: `` order = orders.get(order_id) ``
- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- `app/assistant.py:36`: `` output = issue_refund(**block.input) ``
- Searched for and not found: error handling or a missing-order check
- Searched for and not found: a test of the assistant or its tool loop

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
