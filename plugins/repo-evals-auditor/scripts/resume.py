#!/usr/bin/env python3
"""SessionStart hook: after /clear, or after a long conversation was shortened, say that a plan or an audit is under way.

What it prints is added to Claude's context. It starts nothing: the person still says when to go on.
"""
import json
import sys
from pathlib import Path


def main() -> None:
    here = Path(json.load(sys.stdin).get("cwd") or ".").resolve()
    path = next((p / ".repo-audit/guide/plan.json" for p in (here, *here.parents) if (p / ".repo-audit/guide/plan.json").is_file()), None)
    if not path:
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["phase"] == "before":
        state = json.loads(path.with_name("state.json").read_text(encoding="utf-8"))
        if state["phase"] == "map" or state.get("asked"):
            skill = "implement" if state.get("full") else "audit"  # the full first run begins with an audit
            print(f"An audit of the repo-evals-auditor plugin is under way in {path.parents[2]}. What it found so far is saved on disk. "
                  f"When the person wants to go on, load the skill repo-evals-auditor:{skill} again before anything else, and follow its part on an interrupted audit. Until then, do nothing about it.")
        return
    if data["phase"] == "audit" or data.get("closing"):
        return
    print(f"An implementation plan of the repo-evals-auditor plugin is under way in {path.parents[2]}. All of it is saved on disk. "
          "When the person wants to go on, load the skill repo-evals-auditor:implement again before anything else, since its rules may be gone from this conversation, "
          "and follow its part on continuing after an interruption. Until then, do nothing about it.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError):
        pass  # a hook must never stand in the way of a session
