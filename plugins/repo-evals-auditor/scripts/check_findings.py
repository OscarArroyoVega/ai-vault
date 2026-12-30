#!/usr/bin/env python3
"""Check that findings are well formed and that their evidence is really in the code.

    check_findings.py <findings.json> --repo <repo>

Quotes must appear at the cited line (3 lines of slack). A claim that something is
missing must list searches, and each search must indeed find nothing. Exit 1 on errors.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from find_llm_calls import redact, walk
from store import utf8

# Closing one of these changes what the software does. They go to the improvement report, never into a plan.
APP_AREAS = {"bug", "guardrail", "rl", "other"}
AREAS = {"test", "eval", "dataset", "observability", "feedback"} | APP_AREAS
SEVERITIES = {"high", "medium", "low"}
TEXT = ("id", "title", "why", "action")
SLACK = 3
STEP_CHARS = 90


def for_app(finding: dict) -> bool:
    """Whether this is about the software itself, and not about how it is tested, measured or recorded."""
    return finding.get("area") in APP_AREAS


def squash(text: str) -> str:
    return " ".join(text.split())


def check_story(finding: dict) -> list[str]:
    """The optional parts the guided page draws: now, after and choice."""
    errors = []
    if ("now" in finding) != ("after" in finding):
        errors.append("'now' and 'after' go together")
    for key in ("now", "after"):
        steps = finding.get(key, ["", ""])
        if not isinstance(steps, list) or not 2 <= len(steps) <= 5 or not all(
            isinstance(s, str) and len(s) <= STEP_CHARS for s in steps
        ):
            errors.append(f"'{key}' must be 2 to 5 short steps, at most {STEP_CHARS} characters each")
    if not isinstance(finding.get("fix", ""), str) or len(finding.get("fix", "")) > STEP_CHARS:
        errors.append(f"'fix' must be text of at most {STEP_CHARS} characters")
    if "choice" in finding:
        choice = finding["choice"] if isinstance(finding["choice"], dict) else {}
        options = choice.get("options") if isinstance(choice.get("options"), list) else []
        if not (isinstance(choice.get("question"), str) and 2 <= len(options) <= 4
                and all(isinstance(o, dict) and o.get("label") and o.get("effect") for o in options)
                and choice.get("recommended") in range(len(options))):
            errors.append("'choice' needs a question, 2 to 4 options with label and effect, and the recommended option's index")
        elif len({o["label"] for o in options}) != len(options):
            errors.append("the options of 'choice' need different labels")
    return errors


def check(finding: dict, repo: Path, files: dict) -> list[str]:
    errors = [f"'{k}' must be text" for k in TEXT if not isinstance(finding.get(k), str) or not finding[k].strip()]
    if finding.get("area") not in AREAS:
        errors.append(f"area must be one of {sorted(AREAS)}")
    if finding.get("severity") not in SEVERITIES:
        errors.append(f"severity must be one of {sorted(SEVERITIES)}")
    errors += check_story(finding)
    if redact(json.dumps(finding))[1]:
        errors.append("contains something that looks like a secret; cite the line without the value")
    if not finding.get("evidence"):
        errors.append("needs at least one evidence item")
    for item in finding.get("evidence") or []:
        name, line, quote = item.get("file"), item.get("line"), squash(item.get("quote") or "")
        if name not in files:
            errors.append(f"evidence file not found: {name}")
            continue
        lines = files[name].read_text(encoding="utf-8", errors="replace").splitlines()
        if not isinstance(line, int) or not 1 <= line <= len(lines):
            errors.append(f"{name} has {len(lines)} lines, cited line is {line}")
            continue
        nearby = squash(" ".join(lines[max(0, line - 1 - SLACK): line + SLACK]))
        if len(quote) < 6 or quote not in nearby:
            errors.append(f"quote not found near {name}:{line}: {quote!r}")
    for search in finding.get("absent") or []:
        if not search.get("what"):
            errors.append("each absent search needs 'what': the missing thing in plain words")
        try:
            pattern = re.compile(search["pattern"], re.I)
            scope = re.compile(search.get("paths", ""))
        except (KeyError, re.error) as error:
            errors.append(f"bad search {search}: {error}")
            continue
        names = [n for n in files if scope.search(n)]
        if not names:
            errors.append(f"no file matches the paths {search.get('paths')!r}, so the search proves nothing; check the path or search every file")
        for name in names:
            found = pattern.search(files[name].read_text(encoding="utf-8", errors="replace"))
            if found:
                line = files[name].read_text(encoding="utf-8", errors="replace")[: found.start()].count("\n") + 1
                errors.append(f"claimed absent, but /{search['pattern']}/ matches {name}:{line}")
                break
    return errors


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("findings")
    ap.add_argument("--repo", required=True)
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    data = json.loads(Path(args.findings).read_text(encoding="utf-8"))
    findings = data if isinstance(data, list) else data["findings"]
    files = {rel: Path(path) for path, rel in walk(str(repo), include_tests=True, max_bytes=5_000_000)
             if not rel.startswith(".repo-audit/")}
    bad, seen = 0, set()
    for finding in findings:
        errors = check(finding, repo, files)
        if finding.get("id") in seen:
            errors.append("duplicate id")
        seen.add(finding.get("id"))
        if errors:
            bad += 1
            print(f"{finding.get('id')}:")
            print("\n".join(f"  - {e}" for e in errors))
    print(f"{len(findings) - bad} of {len(findings)} findings pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
