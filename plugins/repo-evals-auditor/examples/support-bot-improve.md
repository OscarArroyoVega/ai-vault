# Improvement report

What the audit, and the work on the plan, found in the software itself. **Nothing here was changed.** Each entry can be used alone: as a task, as an issue, or pasted into Claude Code.

| # | What | Kind | Priority |
| --- | --- | --- | --- |
| 1 | The model can refund any amount it chooses | Missing safeguard | high |
| 2 | The same order can be refunded more than once | Bug | high |
| 3 | Anyone who knows an order number can trigger its refund | Missing safeguard | medium |
| 4 | An unknown order number crashes the chat | Bug | medium |

## Bugs

### 2. The same order can be refunded more than once

Bug, high priority. Found by the audit.

**What happens:** issue_refund marks an order as refunded but never reads that mark before paying. If the customer asks again, resends a request, or the model calls the tool twice, the payment is sent again.

**Suggested fix:** In issue_refund, return an 'already refunded' message before the payment call when order['refunded'] is set. Test that two calls for one order produce exactly one payment. With the real store, make the check atomic and send an idempotency key.

**Where:**

- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- `app/refunds.py:19`: `` order["refunded"] = True ``
- Searched for and not found: code that reads the refunded mark, or an idempotency key
- Searched for and not found: a test that mentions refunds

### 4. An unknown order number crashes the chat

Bug, medium priority. Found by the audit.

**What happens:** A mistyped or invented order id makes the lookup return None, and the next line fails. Nothing catches the error, so the customer gets a server error instead of being asked to check the number.

**Suggested fix:** Return a clear 'order not found' tool result so the model can ask again. Test answer() with a fake Anthropic client that requests a missing order, then replies with text.

**Where:**

- `app/refunds.py:17`: `` order = orders.get(order_id) ``
- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- `app/assistant.py:36`: `` output = issue_refund(**block.input) ``
- Searched for and not found: error handling or a missing-order check
- Searched for and not found: a test of the assistant or its tool loop

## Missing safeguards

### 1. The model can refund any amount it chooses

Missing safeguard, high priority. Found by the audit.

**What happens:** The refund tool pays whatever amount the model sends, with no check against the order total or the 30 and 60 day rules. The policy function calculate_refund is never called, and the model has no tool to look up totals or delivery dates, so a persuasive customer or a wrong guess can pay out too much.

**Suggested fix:** Remove amount from the tool schema. In issue_refund, compute it with calculate_refund(order, today) and refuse when it is 0. Test days 30, 31, 60 and 61, and test that a requested amount cannot change the payout.

**Where:**

- `app/assistant.py:18`: `` "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"}}, ``
- `app/assistant.py:36`: `` output = issue_refund(**block.input) ``
- `app/refunds.py:18`: `` payments.refund(order["payment_id"], amount) ``
- Searched for and not found: any call to calculate_refund outside its definition
- Searched for and not found: a test that mentions refunds

### 3. Anyone who knows an order number can trigger its refund

Missing safeguard, medium priority. Found by the audit.

**What happens:** The chat endpoint does not know who the caller is, and the refund tool accepts any order id. Someone could trigger a refund on a stranger's order. The money goes back to that order's original payment, so the caller does not gain, but the business can still lose the sale.

**Suggested fix:** Identify the customer on /chat from a verified session, pass that id to issue_refund from the server rather than the model, and refuse orders that belong to someone else. Test with one customer asking to refund another's order.

**Where:**

- `app/main.py:12`: `` return {"reply": answer(body["messages"])} ``
- `app/refunds.py:17`: `` order = orders.get(order_id) ``
- Searched for and not found: authentication, a session or a customer id
