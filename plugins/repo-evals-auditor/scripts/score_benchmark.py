#!/usr/bin/env python3
"""Score an audit of a benchmark repository against its planted gaps.

    score_benchmark.py <expected.json> <findings.json>

Extras are high or medium findings that match no planted gap. They may still be
real, so read them; the benchmark only limits how many there can be.
"""
import json
import re
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    expected = json.loads(Path(sys.argv[1]).read_text())
    findings = json.loads(Path(sys.argv[2]).read_text())["findings"]
    important = [f for f in findings if f["severity"] != "low"]

    def matches(gap, f):
        cited = {e["file"] for e in f["evidence"]}
        text = f"{f['title']} {f['why']}"
        return f["area"] in gap["areas"] and cited & set(gap["files"]) and re.search(gap["about"], text, re.I)

    # Pair each gap with its own finding, so one broad finding cannot count for several gaps.
    owner = {}

    def assign(gap, tried):
        for f in important:
            if f["id"] not in tried and matches(gap, f):
                tried.add(f["id"])
                if f["id"] not in owner or assign(owner[f["id"]], tried):
                    owner[f["id"]] = gap
                    return True
        return False

    missed = [gap["id"] for gap in expected["planted"] if not assign(gap, set())]
    for name, gap in owner.items():
        print(f"found  {gap['id']}: {name}")
    for name in missed:
        print(f"MISSED {name}")
    extras = [f for f in important if f["id"] not in owner]
    healthy = set(expected["healthy_files"])
    false_alarms = [f["id"] for f in important if {e["file"] for e in f["evidence"]} <= healthy]
    for f in extras:
        print(f"extra  {f['id']} ({f['severity']}): {f['title']}")
    for name in false_alarms:
        print(f"FALSE ALARM on healthy code: {name}")
    ok = not missed and not false_alarms and len(extras) <= expected["max_important_extras"]
    total = len(expected["planted"])
    print(f"{'PASS' if ok else 'FAIL'}: {total - len(missed)}/{total} planted gaps, {len(extras)} extras, {len(false_alarms)} false alarms")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
