#!/usr/bin/env python3
"""Turn map.json and findings.json into report.md.

    build_report.py <folder with map.json and findings.json>
"""
import json
import re
import sys
from pathlib import Path

from store import utf8

ORDER = {"high": 0, "medium": 1, "low": 2}
AREA = {"test": "Test", "eval": "Eval", "dataset": "Dataset", "guardrail": "Guardrail",
        "observability": "Tracing", "feedback": "Feedback", "rl": "RL and tuning"}


def label(text: str) -> str:
    return re.sub(r'["\[\]{}<>|`\n]', " ", text).strip()


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def files(system: dict) -> str:
    names = system["files"]
    shown = ", ".join(f"`{n}`" for n in names[:4])
    return shown + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def state(item: dict) -> str:
    if item["state"] == "solved":
        return f"solved in commit {item['change']['commit'][:10]}" if item.get("change") else "solved"
    if item["state"] == "no":
        return f"not a problem, the owner said: {item['note']}"
    return {"open": "to decide", "later": "left for later", "planned": "in the implementation plan"}.get(item["state"], "in progress")


def main() -> int:
    utf8()
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(sys.argv[1])
    data = json.loads((folder / "map.json").read_text(encoding="utf-8"))
    findings = sorted(json.loads((folder / "findings.json").read_text(encoding="utf-8"))["findings"], key=lambda f: ORDER[f["severity"]])
    # Once the person works on the guide, it holds the states and the problems that came up later.
    items = json.loads((folder / "guide/items.json").read_text(encoding="utf-8")) if (folder / "guide/items.json").is_file() else {}
    if items:
        findings = json.loads((folder / "guide/problems.json").read_text(encoding="utf-8"))["findings"]
    systems = data["systems"]
    number = {s["id"]: f"n{i}" for i, s in enumerate(systems)}

    out = ["# Repository audit", "", data["summary"], ""]
    settled = [f for f in findings if items.get(f["id"], {}).get("state") in ("solved", "no")]
    important = [f for f in findings if f["severity"] != "low" and f not in settled]
    place = {f["id"]: i for i, f in enumerate(findings, 1)}
    if settled:
        out += ["## Dealt with", ""] + [f"- {place[f['id']]}. {f['title']}: " + state(items[f["id"]]) for f in settled] + [""]
    if important:
        out += ["## Fix first", "", "| # | Finding | Kind | Severity |", "| --- | --- | --- | --- |"]
        out += [f"| {place[f['id']]} | {cell(f['title'])} | {AREA[f['area']]} | {f['severity']} |" for f in important]
    else:
        out.append("**No high or medium findings are open.** Any low ones are listed below.")
    out += ["", "## System map", "", "```mermaid", "flowchart TD"]
    out += [f'  {number[s["id"]]}["{label(s["name"])}<br/>{s["kind"]}"]' for s in systems]
    out += [f"  {number[s['id']]} --> {number[d]}" for s in systems for d in s.get("depends_on", []) if d in number]
    out += ["```", "", "| System | Kind | What it does | Files |", "| --- | --- | --- | --- |"]
    out += [f"| {cell(s['name'])} | {s['kind']} | {cell(s['purpose'])} | {files(s)} |" for s in systems]
    if findings:
        out += ["", "## Findings"]
    for i, f in enumerate(findings, 1):
        now = [f"State: {state(items[f['id']])}", ""] if f["id"] in items else []
        out += ["", f"### {i}. {f['title']}", "", *now, f"**{AREA[f['area']]}, {f['severity']}.** {f['why']}", "",
                f"**Do this:** {f['action']}", "", "Evidence:", ""]
        out += [f"- `{e['file']}:{e['line']}`: `` {' '.join(e['quote'].split())} ``" for e in f["evidence"]]
        out += [f"- Searched for and not found: {a['what']}" for a in f.get("absent") or []]
    if data.get("rung"):
        out += ["", "## Improvement loop", "", data["rung"]]
    if data.get("healthy"):
        out += ["", "## Already in good shape", ""] + [f"- {h}" for h in data["healthy"]]
    if data.get("unknown"):
        out += ["", "## Not verified", ""] + [f"- {u}" for u in data["unknown"]]
    reviews = folder / "reviews.json"
    dropped = [r for r in json.loads(reviews.read_text(encoding="utf-8"))["reviews"] if r["verdict"] == "refute"] if reviews.is_file() else []
    if dropped:
        out += ["", "## Considered and dropped", ""] + [f"- {r['id']}: {r['reason']}" for r in dropped]
    (folder / "report.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {folder / 'report.md'}: {len(important)} high or medium, {len(findings) - len(important)} low")
    return 0


if __name__ == "__main__":
    sys.exit(main())
