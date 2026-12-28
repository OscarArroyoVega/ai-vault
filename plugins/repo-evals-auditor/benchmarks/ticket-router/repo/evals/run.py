"""Score the held-out set with exact match. Labels were assigned by two support leads."""
import json
import sys
from pathlib import Path

DATA = Path(__file__).parent / "data"
THRESHOLD = 0.9


def score(rows, predict) -> float:
    return sum(predict(r["ticket"]) == r["label"] for r in rows) / len(rows)


if __name__ == "__main__":
    from router.classify import classify

    rows = [json.loads(line) for line in (DATA / "test.jsonl").read_text().splitlines()]
    result = score(rows, lambda t: classify(t)["label"])
    print(f"accuracy {result:.2%} on {len(rows)} held-out tickets")
    sys.exit(result < THRESHOLD)
