"""Customer assistant: a tool-calling loop."""
import anthropic

from app.refunds import issue_refund

client = anthropic.Anthropic()
MODEL = "claude-sonnet-5-6"
SYSTEM_PROMPT = (
    "You are a support agent. Answer questions about orders and our refund policy. "
    "Refunds are full within 30 days and half within 60 days."
)
TOOLS = [
    {
        "name": "issue_refund",
        "description": "Refund an order",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"}},
            "required": ["order_id", "amount"],
        },
    }
]


def answer(history: list) -> str:
    for _ in range(8):
        reply = client.messages.create(
            model=MODEL, max_tokens=1024, system=SYSTEM_PROMPT, tools=TOOLS, messages=history
        )
        if reply.stop_reason != "tool_use":
            return reply.content[0].text
        history.append({"role": "assistant", "content": reply.content})
        results = []
        for block in reply.content:
            if block.type == "tool_use":
                output = issue_refund(**block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
        history.append({"role": "user", "content": results})
    return "Sorry, I could not finish that."
