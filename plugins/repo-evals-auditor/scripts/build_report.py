#!/usr/bin/env python3
"""Write report.md, what the tests and evals miss, and improve.md, what was found in the software itself.

    build_report.py <folder with map.json and findings.json>
"""
import re
import sys
from pathlib import Path

from cases import features, lines
from check_findings import for_app
from store import read, save, utf8

ORDER = {"high": 0, "medium": 1, "low": 2}
AREA = {"test": "Test", "eval": "Eval", "dataset": "Dataset", "observability": "Tracing", "feedback": "Feedback",
        "bug": "Bug", "guardrail": "Missing safeguard", "rl": "RL and tuning", "other": "Other"}
GROUPS = (("Bugs", {"bug"}), ("Missing safeguards", {"guardrail"}), ("Other things found", set(AREA) - {"bug", "guardrail"}))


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
    return {"open": "open", "later": "left for later", "planned": "in the implementation plan"}.get(item["state"], "in progress")


def evidence(finding: dict) -> list[str]:
    return [f"- `{e['file']}:{e['line']}`: `` {' '.join(e['quote'].split())} ``" for e in finding["evidence"]] + [
        f"- Searched for and not found: {a['what']}" for a in finding.get("absent") or []]


# ---- what to improve in the software itself ------------------------------------------


def entry(finding: dict, item: dict) -> str:
    """One entry that can be used alone: as a task, as an issue, or pasted into Claude Code."""
    out = [f"### {finding['number']}. {finding['title']}", "",
           f"{AREA[finding['area']]}, {finding['severity']} priority. Found {finding.get('found') or 'by the audit'}.", "",
           f"**What happens:** {finding['why']}", "", f"**Suggested fix:** {finding['action']}", ""]
    if choice := finding.get("choice"):
        out += [f"**Decide first:** {choice['question']}", ""] + [
            f"- {o['label']}{' (suggested)' if i == choice['recommended'] else ''}: {o['effect']}" for i, o in enumerate(choice["options"])] + [""]
    out += ["**Where:**", "", *evidence(finding), ""]
    if item.get("state") == "shown":
        right = [r["command"] for r in item.get("runs") or [] if not r["should_fail"]]
        out += ["**A test shows it:** it is marked as expected to fail" + (f", in commit {item['change']['commit'][:10]}" if item.get("change") else "")
                + (f". Run `{right[-1]}`" if right else "") + ". After the fix, remove that mark: the test has to pass without it.", ""]
    return "\n".join(out)


def improvements(audit: Path, findings: list, items: dict) -> dict:
    """The improvement report, whole and entry by entry. Nothing in it was changed by the audit or the plan."""
    mine = [f for f in findings if (for_app(f) or f.get("found")) and items.get(f["id"], {}).get("state") != "no"]
    each = {f["id"]: entry(f, items.get(f["id"], {})) for f in mine}
    out = ["# Improvement report", "", "What the audit, and the work on the plan, found in the software itself. **Nothing here was changed.** "
           "Each entry can be used alone: as a task, as an issue, or pasted into Claude Code.", ""]
    if mine:
        out += ["| # | What | Kind | Priority |", "| --- | --- | --- | --- |"]
        out += [f"| {f['number']} | {cell(f['title'])} | {AREA[f['area']]} | {f['severity']} |" for f in sorted(mine, key=lambda f: ORDER[f["severity"]])] + [""]
    else:
        out += ["Nothing was found so far.", ""]
    for title, areas in GROUPS:
        if found := [f for f in mine if f["area"] in areas]:
            out += [f"## {title}", ""] + [each[f["id"]] for f in found]
    scored = []
    for feature in features(audit.parent):
        run = next((r for r in reversed(lines(feature.file("runs.jsonl"))) if r.get("scores")), None)
        if run:
            parts = [f"{s['passed']} of {s['total']} {what}" for k, what in (("normal", "in normal use"), ("failure", "of the known failures"), ("added", "of the examples that people added"), ("llm", "of the LLM-generated questions")) if (s := run["scores"].get(k))]
            scored.append(f"- {feature.info['name']}: {', and '.join(parts)} are good. Run \"{run['label']}\", code version {run['commit']}."
                          + (f" The data: {run.get('data') or feature.headline()}" if (levels := feature.levels("test"))["claude"] + levels["developer"] else ""))
    if scored:
        out += ["## What the evals show", "", *scored, "", "After a fix, run the eval again and compare: that shows whether the fix helped.", ""]
    return {"text": "\n".join(out), "each": each}


# ---- the audit ---------------------------------------------------------------------------


def report(data: dict, findings: list, items: dict, dropped: list) -> str:
    """What the tests, evals, data and recording miss."""
    systems = data["systems"]
    number = {s["id"]: f"n{i}" for i, s in enumerate(systems)}
    gaps, app = [f for f in findings if not for_app(f)], [f for f in findings if for_app(f)]
    settled = [f for f in findings if items.get(f["id"], {}).get("state") in ("solved", "no")]
    important = [f for f in gaps if f["severity"] != "low" and f not in settled]
    out = ["# Repository audit", "", data["summary"], ""]
    if settled:
        out += ["## Dealt with", ""] + [f"- {f['number']}. {f['title']}: " + state(items[f["id"]]) for f in settled] + [""]
    if important:
        out += ["## Close first", "", "| # | Gap | Kind | Priority |", "| --- | --- | --- | --- |"]
        out += [f"| {f['number']} | {cell(f['title'])} | {AREA[f['area']]} | {f['severity']} |" for f in important]
    else:
        out.append("**No high or medium gaps are open in the tests and evals.** Any low ones are listed below.")
    if app := [f for f in app if f not in settled]:
        out += ["", "## Found in the software itself", "", "These are not gaps in the tests or evals. The details are in `improve.md`.", ""]
        out += [f"- {f['number']}. {f['title']} ({AREA[f['area']].lower()}, {f['severity']})" for f in app]
    out += ["", "## System map", "", "```mermaid", "flowchart TD"]
    out += [f'  {number[s["id"]]}["{label(s["name"])}<br/>{s["kind"]}"]' for s in systems]
    out += [f"  {number[s['id']]} --> {number[d]}" for s in systems for d in s.get("depends_on", []) if d in number]
    out += ["```", "", "| System | Kind | What it does | Files |", "| --- | --- | --- | --- |"]
    out += [f"| {cell(s['name'])} | {s['kind']} | {cell(s['purpose'])} | {files(s)} |" for s in systems]
    if gaps:
        out += ["", "## Gaps"]
    for f in gaps:
        now = [f"State: {state(items[f['id']])}", ""] if f["id"] in items else []
        out += ["", f"### {f['number']}. {f['title']}", "", *now, f"**{AREA[f['area']]}, {f['severity']}.** {f['why']}", "",
                f"**Do this:** {f['action']}", "", "Evidence:", "", *evidence(f)]
    for title, key in (("Already in good shape", "healthy"), ("Not verified", "unknown")):
        if key == "healthy" and data.get("rung"):
            out += ["", "## Improvement loop", "", data["rung"]]
        if data.get(key):
            out += ["", f"## {title}", ""] + [f"- {x}" for x in data[key]]
    if dropped:
        out += ["", "## Considered and dropped", ""] + [f"- {r['id']}: {r['reason']}" for r in dropped]
    return "\n".join(out) + "\n"


def build(folder: Path) -> tuple[int, int]:
    """Write both files from the present state, and count the gaps and the improvements."""
    # Once the person works on the page, it holds the states and what was found later.
    items = read(folder / "guide/items.json", {})
    findings = read(folder / ("guide/problems.json" if items else "findings.json"))
    findings = sorted(findings if isinstance(findings, list) else findings["findings"], key=lambda f: ORDER[f["severity"]])
    for number, finding in enumerate(findings, 1):
        finding.setdefault("number", number)
    findings.sort(key=lambda f: f["number"])
    dropped = [r for r in read(folder / "reviews.json", {"reviews": []})["reviews"] if r["verdict"] == "refute"]
    better = improvements(folder, findings, items)
    save(folder / "report.md", report(read(folder / "map.json"), findings, items, dropped))
    save(folder / "improve.md", better["text"])
    return sum(not for_app(f) for f in findings), len(better["each"])


def main() -> int:
    utf8()
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(sys.argv[1]).resolve()
    gaps, better = build(folder)
    print(f"Wrote {folder / 'report.md'}: gaps in tests, evals, data and recording: {gaps}")
    print(f"Wrote {folder / 'improve.md'}: things to improve in the software itself: {better}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
