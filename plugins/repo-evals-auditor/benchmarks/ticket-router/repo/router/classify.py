import json
import uuid
from pathlib import Path

import anthropic

from router.labels import LABELS, parse_label

LOG = Path("traces.jsonl")
PROMPT = f"Label the ticket with one word from: {', '.join(LABELS)}."


def write_log(row: dict, log: Path) -> None:
    with log.open("a") as f:
        f.write(json.dumps(row) + "\n")


def classify(ticket: str, client=None, log: Path = LOG) -> dict:
    client = client or anthropic.Anthropic(timeout=20, max_retries=2)
    reply = client.messages.create(
        model="claude-haiku-5-5", max_tokens=5, system=PROMPT, messages=[{"role": "user", "content": ticket}]
    )
    row = {"trace_id": str(uuid.uuid4()), "ticket": ticket, "label": parse_label(reply.content[0].text)}
    write_log(row, log)
    return row


def record_correction(trace_id: str, label: str, log: Path = LOG) -> None:
    if label not in LABELS:
        raise ValueError(label)
    write_log({"trace_id": trace_id, "corrected_label": label}, log)
