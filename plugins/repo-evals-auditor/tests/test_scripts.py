import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"


def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], input=stdin, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "app/refunds.py").write_text("def refund(total):\n    return total * 0.5\n")
    (tmp_path / "app/other.py").write_text("X = 1\n")
    (tmp_path / "tests/test_other.py").write_text("from app.other import X\n")
    return tmp_path


def finding(**changes):
    base = {"id": "a", "area": "test", "severity": "high", "title": "t", "why": "w", "action": "do",
            "evidence": [{"file": "app/refunds.py", "line": 2, "quote": "return total * 0.5"}],
            "absent": [{"what": "a test", "pattern": "refund", "paths": "^tests/"}]}
    return base | changes


def check(repo, *findings):
    path = repo / "findings.json"
    path.write_text(json.dumps({"findings": findings}))
    result = run("check_findings.py", path, "--repo", repo)
    path.unlink()
    return result


def test_true_finding_passes(repo):
    assert check(repo, finding()).returncode == 0


@pytest.mark.parametrize("changes,message", [
    ({"evidence": [{"file": "app/refunds.py", "line": 2, "quote": "return total * 0.9"}]}, "quote not found"),
    ({"evidence": [{"file": "app/refunds.py", "line": 99, "quote": "return total * 0.5"}]}, "has 2 lines"),
    ({"evidence": [{"file": "app/gone.py", "line": 1, "quote": "something"}]}, "file not found"),
    ({"evidence": []}, "at least one evidence"),
    ({"absent": [{"what": "x", "pattern": "app.other", "paths": "^tests/"}]}, "claimed absent, but"),
    ({"severity": "urgent"}, "severity must be"),
    ({"area": "bugs"}, "area must be one of"),
    ({"why": "uses sk-abcdefghijklmnopqrstuvwx"}, "looks like a secret"),
])
def test_unsupported_finding_fails(repo, changes, message):
    result = check(repo, finding(**changes))
    assert result.returncode == 1
    assert message in result.stdout


def edit(path, session="s1", cwd="/"):
    event = {"session_id": session, "cwd": str(cwd), "tool_name": "Write", "tool_input": {"file_path": str(path)}}
    result = run("guard.py", stdin=json.dumps(event))
    assert result.returncode == 0, result.stderr
    return "deny" if '"deny"' in result.stdout else "allow"


def test_guard_blocks_edits_only_during_an_audit(repo):
    code = repo / "app/refunds.py"
    assert edit(code) == "allow"
    run("audit_session.py", "start", repo)
    assert edit(repo / ".repo-audit/map.json") == "allow"
    assert edit(code) == "deny"
    assert edit("app/refunds.py", cwd=repo) == "deny"
    assert edit(repo / ".repo-audit/../app/refunds.py") == "deny"
    assert edit(code, session="someone-else") == "allow"
    assert run("audit_session.py", "finish", repo).returncode == 0
    assert edit(code) == "allow"


def test_guard_expires(repo):
    run("audit_session.py", "start", repo)
    (repo / ".repo-audit/ACTIVE").write_text(json.dumps({"started": time.time() - 4 * 3600, "session": None}))
    assert edit(repo / "app/refunds.py") == "allow"


def test_finish_reports_changes_made_by_any_means(repo):
    run("audit_session.py", "start", repo)
    (repo / "app/refunds.py").write_text("changed\n")
    result = run("audit_session.py", "finish", repo)
    assert result.returncode == 1
    assert "app/refunds.py" in result.stdout


def test_scan_separates_tested_and_untested_files(repo):
    out = repo / "scan.json"
    run("scan_repo.py", repo, "--out", out)
    files = {f["path"]: f for f in json.loads(out.read_text())["source_files"]}
    assert files["app/other.py"]["mentioned_in_tests"] == ["tests/test_other.py"]
    assert files["app/refunds.py"]["mentioned_in_tests"] == []


def test_scan_counts_overlap_between_datasets(repo):
    (repo / "dev.jsonl").write_text('{"t": "the app crashes when I open reports"}\n{"t": "refund please"}\n')
    (repo / "test.jsonl").write_text('{"t": "the app crashes when I open billing"}\n{"t": "hello there"}\n')
    out = repo / "scan.json"
    run("scan_repo.py", repo, "--out", out)
    overlap = {o["file"]: o["count"] for o in json.loads(out.read_text())["dataset_overlap"]}
    assert overlap == {"dev.jsonl": 1, "test.jsonl": 1}


def test_report_handles_no_findings(tmp_path):
    system = {"id": "a", "name": "A [x]", "kind": "code", "purpose": "p", "files": ["a.py"], "depends_on": []}
    (tmp_path / "map.json").write_text(json.dumps({"summary": "s", "systems": [system]}))
    (tmp_path / "findings.json").write_text('{"findings": []}')
    assert run("build_report.py", tmp_path).returncode == 0
    assert "No high or medium gaps" in (tmp_path / "report.md").read_text() and "Nothing was found" in (tmp_path / "improve.md").read_text()
