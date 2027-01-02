import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

GUIDE = Path(__file__).parents[1] / "scripts/guide.py"
WEB = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def guide(*args):
    return subprocess.run([sys.executable, GUIDE, *map(str, args)], capture_output=True, text=True, timeout=30)


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class Page:
    """What the browser does: read the data and send answers, with the key from the address."""

    def __init__(self, address):
        self.base, self.key = address.split("#")

    def call(self, path, body=None, **headers):
        request = urllib.request.Request(self.base + path, headers={"X-Key": self.key} | headers,
                                         data=None if body is None else json.dumps(body).encode())
        try:
            with WEB.open(request, timeout=5) as reply:
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def data(self):
        return self.call("data")[1]["data"]

    def answer(self, **answer):
        return self.call("answer", answer)

    def act(self, finding, act, **more):
        status, body = self.answer(finding=finding, act=act, **more)
        assert status == 200, body

    def item(self, finding):
        return self.data()["items"][finding]


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "pay.py").write_text("def refund(total):\n    return total * 0.5\n\nAPI_KEY = 'sk-ant-REDACTED'\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "start")
    audit = tmp_path / ".repo-audit"
    audit.mkdir()
    (audit / "map.json").write_text(json.dumps({"summary": "s", "systems": [
        {"id": "pay", "name": "Pay", "kind": "code", "purpose": "p", "files": ["pay.py"], "depends_on": []}]}))
    base = {"area": "test", "severity": "low", "why": "w", "action": "do", "now": ["a", "b"], "after": ["a", "c"],
            "evidence": [{"file": "pay.py", "line": 2, "quote": "return total * 0.5"}]}
    choice = {"question": "q", "recommended": 0, "options": [{"label": "A", "effect": "x"}, {"label": "B", "effect": "y"}]}
    (audit / "findings.json").write_text(json.dumps({"findings": [
        base | {"id": "one", "title": "First"}, base | {"id": "two", "title": "Second", "severity": "high", "choice": choice}]}))
    yield tmp_path
    guide("close", tmp_path)


@pytest.fixture
def page(repo):
    result = guide("open", repo, "--new", "--no-browser")
    assert result.returncode == 0, result.stderr
    return Page(address(result))


def address(opened):
    return next(word for word in opened.stdout.split() if word.startswith("http://127.0.0.1:"))


@pytest.fixture
def problems(repo, page):
    """The page with the problems on it."""
    assert guide("ask", repo, "map", "--wait", 0).returncode == 3
    assert page.answer(ok=True, ask=1)[0] == 200
    shown = guide("problems", repo)
    assert shown.returncode == 0, shown.stderr
    return page


def job(repo):
    result = guide("next", repo, "--wait", 0)
    return json.loads(result.stdout) if result.returncode == 0 else result.returncode


def plan(repo, finding, files=("pay.py",)):
    folder = repo / ".repo-audit/plans"
    folder.mkdir(exist_ok=True)
    (folder / f"{finding}.json").write_text(json.dumps({"change": "c", "files": files, "check": "k"}))
    return guide("plan", repo, "--finding", finding)


def ask_for_tracing(repo, page, *calls):
    """In the annotate skill, the person can ask for work: here, to record what is missing for some AI calls."""
    assert guide("open", repo, "--evaluate", "--no-browser").returncode == 0
    fields = {f: {"state": "missing"} for f in ("input", "output", "model", "version", "cost", "time", "error", "request_id")}
    (repo / ".repo-audit/observe.json").write_text(json.dumps({"summary": "s", "calls": [
        {"id": c, "name": c, "system": "pay", "file": "pay.py", "line": 1, "quote": "def refund(total):", "fields": fields} for c in ("a", "b")]}))
    assert guide("observe", repo).returncode == 0
    for call, note in calls:
        assert page.answer(observe=call, note=note)[0] == 200


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-qm", "fix")
    return git(repo, "rev-parse", "HEAD")


def test_the_audit_only_reads(repo, problems):
    page = problems
    assert page.answer(finding="one", act="fix")[0] == 400
    assert "only reads" in page.answer(observe="a")[1]["error"]
    assert "only reads" in page.answer(feature="a", act="start", good="g")[1]["error"]
    page.act("one", "no", note="fine")
    assert "First" not in page.data()["improve"]["text"] and "the owner said: fine" in (repo / ".repo-audit/report.md").read_text()
    page.act("one", "back")
    assert page.item("one") == {"state": "open", "note": "", "since": page.item("one")["since"]}
    assert job(repo) == 3


def test_what_was_asked_for_is_planned_approved_and_reviewed(repo, problems):
    page, one, two = problems, "record-a", "record-b"
    ask_for_tracing(repo, page, ("a", ""), ("b", "careful"))
    assert job(repo) == {"do": "plan", "finding": one, "note": ""}  # in the order they were picked
    assert plan(repo, one).returncode == 0
    assert job(repo) == {"do": "plan", "finding": two, "note": "careful"}
    assert plan(repo, two).returncode == 0
    assert job(repo) == 3  # both plans wait for the person

    page.act(two, "approve")
    failed = guide("run", repo, "--finding", two, "--label", "before", "--should-fail", "--", sys.executable, "-c", "print('boom'); raise SystemExit(4)")
    assert failed.returncode == 4
    guide("run", repo, "--finding", two, "--label", "after", "--", sys.executable, "-c", "")
    sha = commit(repo, "pay.py", "def refund(total):\n    return total\n")
    assert guide("change", repo, "--finding", two, "--commit", sha, "--summary", "s").returncode == 0
    item = page.item(two)
    assert item["state"] == "review" and page.item(one)["state"] == "approve"
    assert "+    return total" in item["change"]["diff"] and item["change"]["unplanned"] == []
    assert (item["runs"][0]["code"], item["runs"][0]["output"].strip()) == (4, "boom")

    page.act(two, "redo", note="also log it")
    assert job(repo)["commit"] == sha and job(repo)["note"] == "also log it"
    assert [r["label"] for r in page.item(two)["runs"]] == ["before"]  # the result of the old version is gone
    sha = commit(repo, "other.py", "x = 1\n")
    guide("change", repo, "--finding", two, "--commit", sha)
    assert page.item(two)["change"]["unplanned"] == ["other.py"]
    page.act(two, "keep")
    assert page.item(two)["state"] == "solved"
    assert page.answer(finding=two, act="redo", note="")[0] == 400  # it can be reopened, with a reason

    assert page.answer(finish=True)[0] == 200
    assert job(repo) == {"do": "finish"}
    guide("done", repo, "bye")
    assert page.data()["state"]["phase"] == "done" and job(repo) == 3
    page.act(one, "approve")  # finished work can be taken up again
    assert job(repo)["do"] == "fix"
    assert git(repo, "status", "--short") == ""


def test_undo_and_questions(repo, problems):
    page, one = problems, "record-a"
    ask_for_tracing(repo, page, ("a", ""))
    assert guide("stuck", repo, "Which one?", "--finding", one).returncode == 0
    assert page.item(one)["question"] == "Which one?" and job(repo) == 3
    page.act(one, "reply", note="the first")
    assert job(repo) == {"do": "plan", "finding": one, "note": "the first", "question": "Which one?"}
    plan(repo, one)
    page.act(one, "approve")
    guide("change", repo, "--finding", one, "--commit", commit(repo, "pay.py", "x = 1\n"))
    page.act(one, "undo")
    assert job(repo)["do"] == "undo"
    assert guide("undone", repo, "--finding", one).returncode == 0
    assert page.item(one)["state"] == "open"
    page.act(one, "fix")
    assert set(job(repo)) == {"do", "finding", "note"}  # nothing is left of the first attempt


def test_nothing_is_changed_without_an_approved_plan(repo, problems):
    ask_for_tracing(repo, problems, ("a", ""))
    sha = git(repo, "rev-parse", "HEAD")
    for name in ("one", "record-a"):  # what the audit found, and work that is still being planned
        assert guide("change", repo, "--finding", name, "--commit", sha).returncode == 2
        assert guide("run", repo, "--finding", name, "--label", "x", "--", "true").returncode == 2
    assert plan(repo, "one").returncode == 2
    (repo / ".repo-audit/plans/record-a.json").write_text('{"change": "c"}')
    assert "lacks files, check" in guide("plan", repo, "--finding", "record-a").stderr


def test_what_is_not_a_problem_is_handed_to_the_next_audit(repo, problems):
    problems.act("one", "no", note="fine")
    guide("open", repo, "--new", "--no-browser")
    rejected = json.loads((repo / ".repo-audit/guide/rejected.json").read_text())
    assert rejected == [{"id": "one", "title": "First", "note": "fine"}]
    assert problems.data()["items"] == {} and problems.data()["findings"] == []


def test_only_the_page_with_the_key_can_read_or_answer(repo, page):
    guide("ask", repo, "map", "--wait", 0)
    good = {"ask": 1, "ok": True}
    assert page.call("data", **{"X-Key": "wrong"})[0] == 403
    assert page.call("data", Host="evil.example:80")[0] == 403
    assert page.call("answer", good, **{"X-Key": ""})[0] == 403
    assert page.data()["state"]["waiting"]


def test_the_page_uses_only_what_the_plugin_ships(page):
    with WEB.open(page.base, timeout=5) as reply:
        html, policy = reply.read().decode(), reply.headers["Content-Security-Policy"]
    assert "http://www.w3.org" in html and html.count("http") == 1  # the name of the SVG format, and no link
    assert "default-src 'none'" in policy
    fonts = re.findall(r"url\((fonts/[^)]+)\)", html)
    assert fonts
    for font in fonts:
        with WEB.open(page.base + font, timeout=5) as reply:
            assert reply.read(4) == b"wOF2"
    with pytest.raises(urllib.error.HTTPError):
        WEB.open(page.base + "fonts/OFL.txt", timeout=5)


def test_the_map_is_asked_once_until_it_is_answered(repo, page):
    assert page.answer(ok=True)[0] == 400  # nothing is being asked
    assert page.answer(finding="one", act="no", note="x")[0] == 400  # no problems yet
    for _ in range(2):
        assert guide("ask", repo, "map", "--wait", 0).returncode == 3
    assert page.data()["state"]["ask"] == 1
    assert page.answer(ok="yes")[0] == 400
    assert page.answer(ok=False)[0] == 400  # what is wrong with it?
    assert page.answer(ok=True, ask=7)[0] == 400  # an old tab
    assert page.answer(ok=True, note="hi")[0] == 200
    assert json.loads((repo / ".repo-audit/guide/mapanswer.json").read_text()) == {"ok": True, "note": "hi", "source": "page"}
    late = guide("ask", repo, "map", "--wait", 0)  # it arrived between two waits
    assert late.returncode == 0 and json.loads(late.stdout)["note"] == "hi"
    assert guide("ask", repo, "map", "--wait", 0).returncode == 3 and page.data()["state"]["ask"] == 2


def test_answers_that_do_not_fit_are_refused(repo, problems):
    for wrong in ({"finding": "x", "act": "no", "note": "n"}, {"finding": "one", "act": "keep"}, {"finding": "one", "act": "no", "note": " "},
                  {"finding": "one", "act": "back"}, {"finding": "one", "act": "no", "note": "n", "seen": "review"}, {}):
        assert problems.answer(**wrong)[0] == 400, wrong
    assert problems.call("answer", [])[0] == 400
    assert {i["state"] for i in problems.data()["items"].values()} == {"open"}
    assert guide("answer", repo, '{"finding": "one", "act": "no", "note": "n"}').returncode == 0  # said in the chat
    assert problems.item("one")["state"] == "no"
    assert "has begun" in guide("problems", repo).stderr


def test_problems_need_real_evidence_and_hide_secrets(repo, problems):
    finding = problems.data()["findings"][0]
    assert (finding["id"], finding["number"]) == ("two", 1)  # the most serious first
    assert finding["evidence"][0]["code"][1] == "    return total * 0.5"
    assert "sk-ant" not in json.dumps(finding)
    path = repo / ".repo-audit/findings.json"
    path.write_text(path.read_text().replace("* 0.5", "* 0.9"))
    result = guide("problems", repo)
    assert result.returncode == 2 and "quote not found" in result.stderr


@pytest.mark.parametrize("change, message", [
    ({"now": ["a"]}, "'now' must be 2 to 5"),
    ({"after": ["a", "b" * 91]}, "'after' must be 2 to 5"),
    ({"fix": "b" * 91}, "'fix'"),
    ({"choice": {"question": "q", "options": [], "recommended": 0}}, "'choice' needs"),
])
def test_the_parts_the_page_draws_are_checked(repo, change, message):
    path = repo / ".repo-audit/findings.json"
    data = json.loads(path.read_text())
    data["findings"][0] |= change
    path.write_text(json.dumps(data))
    result = subprocess.run([sys.executable, GUIDE.with_name("check_findings.py"), path, "--repo", repo], capture_output=True, text=True)
    assert result.returncode == 1 and message in result.stdout


def test_a_map_that_does_not_match_the_repository_is_refused(repo, page):
    path = repo / ".repo-audit/map.json"
    data = json.loads(path.read_text())
    data["systems"][0] |= {"entry": "pay.py:99", "files": ["gone.py"], "depends_on": ["nobody"], "kind": "magic"}
    path.write_text(json.dumps(data))
    result = guide("ask", repo, "map", "--wait", 0)
    assert result.returncode == 2
    for part in ("outside the file", "gone.py does not exist", "'nobody'", "kind must be"):
        assert part in result.stderr


def test_a_search_in_no_files_proves_nothing(repo):
    path = repo / ".repo-audit/findings.json"
    data = json.loads(path.read_text())
    data["findings"][0]["absent"] = [{"what": "a test", "pattern": "zzz", "paths": "^nowhere/"}]
    path.write_text(json.dumps(data))
    result = subprocess.run([sys.executable, GUIDE.with_name("check_findings.py"), path, "--repo", repo], capture_output=True, text=True)
    assert result.returncode == 1 and "proves nothing" in result.stdout


BUG = {"id": "rounds", "area": "bug", "severity": "high", "title": "Half is always paid", "why": "People get too little.", "action": "Read the policy.",
       "evidence": [{"file": "pay.py", "line": 2, "quote": "return total * 0.5"}],
       "choice": {"question": "Pay a used order?", "recommended": 1, "options": [{"label": "Yes", "effect": "x"}, {"label": "No", "effect": "y"}]}}


def add_bug(repo, **more):
    path = repo / ".repo-audit/findings.json"
    data = json.loads(path.read_text())
    data["findings"].append(BUG | more)
    path.write_text(json.dumps(data))


def test_bugs_go_to_the_improvement_report_and_gaps_to_the_audit(repo, page):
    add_bug(repo)
    guide("ask", repo, "map", "--wait", 0)
    page.answer(ok=True)
    assert guide("problems", repo).returncode == 0
    audit, better = ((repo / f".repo-audit/{name}.md").read_text(encoding="utf-8") for name in ("report", "improve"))
    assert "Half is always paid (bug, high)" in audit and "People get too little" not in audit and "Do this:** do" in audit
    for part in ("### 2. Half is always paid", "**What happens:** People get too little.", "- No (suggested): y", "`pay.py:2`", "Found by the audit"):
        assert part in better, part
    assert "Second" not in better  # a gap in the tests
    data = page.data()
    assert {f["id"]: f["app"] for f in data["findings"]} == {"one": False, "two": False, "rounds": True}
    assert data["improve"]["each"]["rounds"] in data["improve"]["text"] and list(data["improve"]["each"]) == ["rounds"]


def test_a_page_of_an_older_version_is_replaced(repo, page):
    assert address(guide("open", repo, "--no-browser")).startswith(page.base)  # the same version keeps running

    class Old(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data": {"plan": null}}')

    old = ThreadingHTTPServer(("127.0.0.1", 0), Old)
    threading.Thread(target=old.serve_forever, daemon=True).start()
    path = repo / ".repo-audit/guide/server.json"
    path.write_text(json.dumps({"port": old.server_port, "key": "k", "pid": 0}))
    new = address(guide("open", repo, "--no-browser"))
    old.shutdown()
    assert f":{old.server_port}/" not in new and Page(new).data()["page"]


def test_a_bug_seen_without_a_plan_is_added_too(repo, problems):
    guide("open", repo, "--evaluate", "--no-browser")
    (repo / ".repo-audit/implement").mkdir(exist_ok=True)
    (repo / ".repo-audit/implement/found.json").write_text(json.dumps([BUG]))
    added = subprocess.run([sys.executable, GUIDE.parent / "implement.py", "found", repo], capture_output=True, text=True)
    assert added.returncode == 0, added.stderr
    assert "Found while working on the evals" in (repo / ".repo-audit/improve.md").read_text() and problems.data()["plan"] is None
