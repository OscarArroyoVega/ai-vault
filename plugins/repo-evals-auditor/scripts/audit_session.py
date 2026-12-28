#!/usr/bin/env python3
"""Start or finish a read-only audit.

    audit_session.py start <repo>    create .repo-audit/ and fingerprint every file
    audit_session.py finish <repo>   report files that changed since start (exit 1 if any)
"""
import hashlib
import json
import sys
import time
from pathlib import Path

from find_llm_calls import SKIP_DIRS

# Caches written by running a test suite are not changes to the repository.
IGNORED = (SKIP_DIRS - {"env", "vendor"}) | {".repo-audit"}


def fingerprint(repo: Path) -> dict:
    result = {}
    for path in sorted(repo.rglob("*")):
        rel = path.relative_to(repo)
        if path.is_file() and not path.is_symlink() and not IGNORED & set(rel.parts):
            with path.open("rb") as f:
                result[rel.as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] not in ("start", "finish"):
        print(__doc__, file=sys.stderr)
        return 2
    repo = Path(sys.argv[2]).resolve()
    if not repo.is_dir():
        print(f"error: {repo} is not a folder", file=sys.stderr)
        return 2
    folder = repo / ".repo-audit"
    marker, before = folder / "ACTIVE", folder / "fingerprint.json"
    if sys.argv[1] == "start":
        folder.mkdir(exist_ok=True)
        (folder / ".gitignore").write_text("*\n")
        before.write_text(json.dumps(fingerprint(repo)))
        marker.write_text(json.dumps({"started": time.time(), "session": None}))
        print(f"Audit started. Outputs go to {folder}. File edits elsewhere in the repository are blocked.")
        return 0
    if not before.is_file():
        print("error: no audit was started here", file=sys.stderr)
        return 2
    old, new = json.loads(before.read_text()), fingerprint(repo)
    marker.unlink(missing_ok=True)
    changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    if changed:
        print("Files changed during the audit (by the audit or by someone else):")
        print("\n".join(f"  {c}" for c in changed))
        return 1
    print("The read-only part is over. No repository file changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
