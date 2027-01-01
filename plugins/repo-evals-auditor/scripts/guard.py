#!/usr/bin/env python3
"""PreToolUse hook: keep an audit read-only, and recorded answers out of the conversation.

While an audit is active, files can be edited only inside .repo-audit/.

It covers the file-editing tools. Shell commands are covered by
`audit_session.py finish`, which reports any repository file that changed.
"""
import json
import re
import sys
import time
from pathlib import Path

MAX_AGE = 3 * 60 * 60  # an abandoned audit stops blocking edits after three hours


PRIVATE = re.compile(r"\.repo-audit/(cases(/([a-z0-9-]+))?|export/[^\s'\"]*jsonl)")


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))


def main() -> None:
    event = json.load(sys.stdin)
    tool_input = event.get("tool_input", {})
    if event.get("tool_name") in ("Read", "Grep", "Glob", "Bash", "PowerShell"):
        # Catches the plain ways to open recorded answers; it cannot catch every shell command.
        asked = " ".join(str(tool_input.get(k) or "") for k in ("file_path", "path", "glob", "pattern", "command")).replace("\\", "/")
        if found := PRIVATE.search(asked):
            root = next((p for p in (Path(event.get("cwd", ".")), Path(event.get("cwd", ".")) / asked.split("/.repo-audit/")[0].split()[-1]) if (p / ".repo-audit").is_dir()), None)
            info = root / ".repo-audit/cases" / (found[3] or "") / "feature.json" if root else None
            known = json.loads(info.read_text(encoding="utf-8")) if info and info.is_file() else {}
            if not (known.get("suggest") or known.get("draft")):
                deny("These are recorded answers of real people. Claude reads them only after the person asks on the page for suggestions or for a first version.")
        return
    name = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not name:
        return
    target = (Path(event.get("cwd", ".")) / name).resolve()
    marker = next((p / ".repo-audit/ACTIVE" for p in target.parents if (p / ".repo-audit/ACTIVE").is_file()), None)
    if marker is None or target.is_relative_to(marker.parent):
        # The first edit inside the audit folder tells us which session is auditing,
        # so that other sessions in the same repository are left alone.
        if marker is not None:
            state = json.loads(marker.read_text())
            if not state.get("session"):
                state["session"] = event.get("session_id")
                marker.write_text(json.dumps(state))
        return
    state = json.loads(marker.read_text())
    if time.time() - state["started"] > MAX_AGE:
        return
    if state.get("session") not in (None, event.get("session_id")):
        return
    reason = (
        f"A read-only audit is running, so {target.name} was not changed. "
        "End the audit with audit_session.py finish before editing the repository."
    )
    deny(reason)


if __name__ == "__main__":
    main()
