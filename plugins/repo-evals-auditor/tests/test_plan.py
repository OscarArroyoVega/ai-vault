"""The implementation plan: its questions, its form, and who may do what and when."""
import json
import subprocess
import sys
import time

import pytest

from test_guide import BUG, add_bug, commit, guide, page, repo  # noqa: F401  (fixtures)

SCRIPTS = __import__("pathlib").Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from cases import Bad  # noqa: E402
from diagram import faults  # noqa: E402
from guide import Guide, open_audit  # noqa: E402
from plan import of_app  # noqa: E402

FIELDS = ("input", "output", "model", "version", "cost", "time", "error", "request_id")
OPTIONS = [{"label": "Docker", "effect": "x"}, {"label": "Local", "effect": "y"}]
QUESTIONS = {"questions": [{"id": "viewer", "question": "Where?", "why": "w", "recommended": 0, "options": OPTIONS}], "skipped": {"texts": "nothing private"}}


def implement(*args):
    return subprocess.run([sys.executable, SCRIPTS / "implement.py", *map(str, args)], capture_output=True, text=True, timeout=30, encoding="utf-8")


GUIDE = {"task": "other", "why": "It has to work on your computer.", "steps": ["Open the page."]}


def sub(name="one", who="claude", by="command", **more):
    return {"id": name, "title": name, "who": who, "what": "w", "checks": [{"id": "c", "label": "It works", "by": by}]} | ({"guide": GUIDE} if who == "you" else {}) | more


def a_plan(**more):
    return {"summary": "s", "steps": [
        {"id": "setup", "title": "Setup", "goal": "g", "substeps": [sub("tool", installs=["tool==1.2"], undo="remove it"), sub("look", "you", "you")]},
        {"id": "fix", "title": "Fix", "goal": "g", "substeps": [sub("two", findings=["two"], files=["pay.py"], app={"pay.py": "it only records the call"}, feature="pay-chat")]}],
        "left_out": {"one": "small"}} | more


def drawn(plan):
    """Diagrams that fit any plan: one piece for each step, and a link for each touched file."""
    first = [(s["id"], s["substeps"][0]["id"]) for s in plan["steps"] if s.get("id") and s.get("substeps")]
    return {"pieces": [{"id": f"new-{s}", "name": s, "kind": "test", "about": "a", "by": f"{s}/{p}"} for s, p in first],
            "links": [{"from": f"new-{s}", "to": "pay", "by": f"{s}/{p}", "what": "refunds"} for s, p in first]
            + [{"from": "pay", "to": f"new-{s['id']}", "by": f"{s['id']}/{p['id']}", "what": "calls"} for s in plan["steps"] for p in s.get("substeps") or [] if p.get("app")]}


class Work:
    """Both sides of the plan, without a page or a process for each command."""

    def __init__(self, repo):  # noqa: F811
        self.repo, self.guide = repo, Guide(repo)
        self.plan, self.folder = self.guide.plan, repo / ".repo-audit/implement"
        self.folder.mkdir()

    def say(self, plan, **more):
        self.guide.record({"plan": plan, **more}, "test")

    def ask(self, questions=None):
        (self.folder / "questions.json").write_text(json.dumps(questions or QUESTIONS))
        self.plan.show_questions()

    def show(self, plan):
        (self.folder / "plan.json").write_text(json.dumps(plan))
        (self.folder / "diagram.json").write_text(json.dumps(drawn(plan)))
        self.plan.show()

    def job(self):
        return (self.guide.job() or {}).get("do")

    def run(self, check, code=0, should_fail=False):
        return self.plan.ran(check, {"label": "", "command": "x", "code": code, "should_fail": should_fail, "output": "", "seconds": 0})

    def state(self, step):
        return next(s["state"] for s in self.plan.view()["steps"] if s["id"] == step)

    def items(self):
        return {k: v["state"] for k, v in self.guide.items().items()}


@pytest.fixture
def work(repo):  # noqa: F811
    (repo / ".repo-audit/observe.json").write_text(json.dumps({"summary": "s", "calls": [
        {"id": "pay-chat", "name": "Pay chat", "system": "pay", "file": "pay.py", "line": 1, "quote": "def refund(total):", "fields": {f: {"state": "missing"} for f in FIELDS}}]}))
    work = Work(repo)
    work.guide.reset()
    work.guide.show_problems()
    work.guide.show_observe()
    work.plan.start()
    return work


@pytest.fixture
def planning(work):
    """The person chose both problems and the AI call, and answered the questions."""
    work.ask()
    work.say("begin", scope=["one", "two"], calls=["pay-chat"], note="quick please")
    work.say("answers", answers={"viewer": {"option": "Docker"}, "choice-two": {"option": "", "note": "something else"}})
    return work


@pytest.fixture
def approved(planning):
    planning.show(a_plan())
    planning.say("approve")
    return planning


@pytest.fixture
def started(approved):
    approved.say("start", step="setup")
    return approved


def refuse(words, act, *args, **more):
    with pytest.raises(Bad) as error:
        act(*args, **more)
    assert words in str(error.value), error.value


def test_the_site_opens_on_a_finished_audit_only(repo):  # noqa: F811
    marker, findings = repo / ".repo-audit/ACTIVE", repo / ".repo-audit/findings.json"
    marker.write_text("{}")
    assert "still running" in implement("open", repo, "--no-browser").stderr
    marker.unlink()
    kept = findings.read_text()
    findings.unlink()
    assert "no audit here yet" in implement("open", repo, "--no-browser").stdout
    findings.write_text(kept)
    __import__("shutil").rmtree(repo / ".repo-audit/guide")
    opened = implement("open", repo, "--no-browser")
    assert opened.returncode == 0 and "Nobody checked yet" in opened.stdout
    asked = implement("next", repo, "--wait", 0)
    assert json.loads(asked.stdout)["do"] == "questions"
    assert "No plan yet" in implement("show", repo).stdout
    base = opened.stdout.split("open at ")[1].split("#")[0]
    from test_guide import WEB
    for name, kind in (("plan.js", "text/javascript"), ("data.js", "text/javascript"), ("diagram.js", "text/javascript"), ("plan.css", "text/css")):
        with WEB.open(base + name, timeout=5) as reply:
            assert reply.headers["Content-Type"].startswith(kind) and len(reply.read()) > 1000


def test_from_the_audit_to_the_last_check(work):
    assert work.job() == "questions"
    work.ask()
    assert work.job() is None  # the person reads the audit
    work.say("begin", scope=["two", "one"], calls=["pay-chat"], note="quick → please")
    assert [q["id"] for q in work.plan.view()["questions"]] == ["viewer", "choice-two"]  # the audit's own choice is asked too
    refuse("no answer yet", work.say, "answers", answers={"viewer": {"option": "Docker"}})
    refuse("no answer yet", work.say, "answers", answers={"viewer": {"option": "Moon"}, "choice-two": {"option": "A"}})
    work.say("answers", answers={"viewer": {"option": "Docker"}, "choice-two": {"option": "B"}})
    job = work.guide.job()
    assert job["do"] == "write-plan" and job["note"] == "quick → please" and job["answers"]["choice-two"]["option"] == "B"

    work.show(a_plan())
    assert work.plan.view()["steps"][0]["state"] == "draft" and "A draft" in (work.repo / ".repo-audit/plan.md").read_text(encoding="utf-8")
    assert work.items() == {"one": "open", "two": "open"}
    work.say("approve")
    assert work.items() == {"one": "later", "two": "planned"} and work.job() is None  # nothing starts by itself
    work.say("start", step="setup")
    assert work.guide.job()["substep"] == "setup/tool"
    work.run("setup/tool/c")
    work.plan.built("setup/tool", "done", None)
    assert work.job() is None and work.state("setup") == "doing"  # the person has to look first
    work.say("tick", step="setup", check="setup/look/c")
    assert work.state("setup") == "review"
    work.say("keep", step="setup")
    assert (work.state("setup"), work.state("fix")) == ("done", "ready") and work.job() is None

    work.say("start", step="fix")
    work.run("fix/two/c", 1, True)
    work.run("fix/two/c")
    change = work.guide.change(commit(work.repo, "pay.py", "def refund(total):\n    return total\n"), "s")
    work.plan.built("fix/two", "done", change)
    work.say("keep", step="fix")
    item = work.guide.items()["two"]
    assert item["state"] == "solved" and "+    return total" in item["change"]["diff"] and len(item["runs"]) == 2
    assert work.job() == "close"
    work.plan.close("bye")
    assert work.job() is None and "- [x] It works" in (work.repo / ".repo-audit/plan.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("change, message", [
    ({"skipped": {}}, "ask 'texts'"),
    ({"questions": []}, "ask 'viewer'"),
    ({"questions": [QUESTIONS["questions"][0] | {"options": OPTIONS[:1]}]}, "2 to 4 different options"),
    ({"questions": [QUESTIONS["questions"][0] | {"recommended": 5}]}, "'recommended'"),
    ({"questions": [QUESTIONS["questions"][0] | {"finding": "gone"}]}, "no problem 'gone'"),
])
def test_questions_that_are_not_ready_are_refused(work, change, message):
    refuse(message, work.ask, QUESTIONS | change)


def broken(change):
    plan = a_plan()
    change(plan)
    return plan


@pytest.mark.parametrize("change, message", [
    (lambda p: p["steps"].pop(0), "first step is the one with id 'setup'"),
    (lambda p: p["steps"][0]["substeps"][0].pop("undo"), "say in 'undo'"),
    (lambda p: p["steps"][1]["substeps"][0].pop("app"), "fix/two: pay.py\n"),
    (lambda p: p["steps"][1]["substeps"][0].update(app={"pay.py": " "}), "why it still does the same"),
    (lambda p: p["steps"][1]["substeps"][0]["app"].update({"x.py": "y"}), "'app' names x.py"),
    (lambda p: p["steps"].extend({"id": f"s{i}", "title": "t", "goal": "g", "substeps": [sub()]} for i in range(7)), "1 to 8 steps"),
    (lambda p: p["steps"][1]["substeps"].extend(sub(f"n{i}", checks=[{"id": f"c{j}", "label": "l", "by": "command"} for j in range(6)]) for i in range(6)), "39 checks, and at most 35"),
    (lambda p: p["steps"][0]["substeps"][0].update(installs=["tool"]), "exact version"),
    (lambda p: p["steps"][1]["substeps"][0].update(installs=["x==1.0"], undo="u"), "every install in the setup step"),
    (lambda p: p["steps"][1]["substeps"][0].update(findings=[]), "problem 'two' belongs"),
    (lambda p: p["left_out"].update(two="also"), "problem 'two' belongs"),
    (lambda p: p["steps"][1]["substeps"][0].pop("feature"), "no substep has the feature 'pay-chat'"),
    (lambda p: p["steps"][1]["substeps"][0].update(checks=[]), "needs 1 to 6 checks"),
    (lambda p: p["steps"][0]["substeps"][1]["checks"][0].update(by="command"), "is the person's"),
    (lambda p: p["steps"][1]["substeps"][0]["checks"][0].update(by="data", needs="examples"), "'at_least'"),
    (lambda p: p["steps"][1]["substeps"][0]["checks"][0].update(by="data", needs="luck"), "'needs' is one of"),
    (lambda p: p.update(viewer="javascript:alert(1)"), "'viewer' is the address"),
    (lambda p: p.update(summary="key sk-ant-" + "a1B2" * 8), "looks like a secret"),
])
def test_a_plan_with_a_gap_is_refused(planning, change, message):
    refuse(message, planning.show, broken(change))
    assert planning.plan.data["phase"] == "planning"


def test_nothing_is_built_before_the_person_starts_the_step(approved):
    refuse("has to start it first", approved.run, "setup/tool/c")
    refuse("has to start it first", approved.plan.built, "setup/tool", "s", None)
    result = implement("run", approved.repo, "--check", "setup/tool/c", "--", sys.executable, "-c", "open('ran', 'w')")
    assert result.returncode == 2 and not (approved.repo / "ran").exists()
    refuse("not possible now", approved.say, "start", step="fix")  # one step after the other


def test_a_check_is_green_only_after_a_run_that_worked(started):
    refuse("have not passed yet: c", started.plan.built, "setup/tool", "s", None)
    assert started.run("setup/tool/c", 1) == "failed"
    refuse("have not passed yet: c", started.plan.built, "setup/tool", "s", None)
    assert started.run("setup/tool/c") == "ok"
    assert started.run("setup/tool/c", 0, True) == "failed"  # a test that passes on broken code proves nothing
    assert started.run("setup/tool/c", 1, True) == "ok"
    refuse("the person's own", started.run, "setup/look/c")
    refuse("no command check", started.run, "setup/tool/x")
    real = implement("run", started.repo, "--check", "setup/tool/c", "--", sys.executable, "-c", "print('→ boom'); raise SystemExit(3)")
    assert real.returncode == 1 and "→ boom" in real.stdout and "now: failed" in real.stdout


def test_only_the_person_ticks_skips_and_keeps(started):
    started.run("setup/tool/c")
    started.plan.built("setup/tool", "s", None)
    refuse("not possible now", started.say, "keep", step="setup")
    refuse("needs a reason", started.say, "waive", step="setup", check="setup/look/c")
    refuse("cannot be ticked", started.say, "tick", step="setup", check="setup/tool/c")
    started.say("waive", step="setup", check="setup/look/c", note="no time")
    started.say("keep", step="setup")
    text = (started.repo / ".repo-audit/plan.md").read_text(encoding="utf-8")
    assert "- [-] It works: no time" in text


def test_a_requested_change_needs_new_results(started):
    started.run("setup/tool/c")
    sha = commit(started.repo, "tool.txt", "1\n")
    started.plan.built("setup/tool", "s", started.guide.change(sha, "s"))
    started.say("tick", step="setup", check="setup/look/c")
    assert started.plan.view()["steps"][0]["substeps"][0]["change"]["unplanned"] == ["tool.txt"]
    refuse("needs a note", started.say, "redo", step="setup", substep="tool")
    started.say("redo", step="setup", substep="tool", note="the other way")
    job = started.guide.job()
    assert (job["do"], job["note"], job["commits"]) == ("build", "the other way", [sha])
    refuse("have not passed yet", started.plan.built, "setup/tool", "s", None)
    started.run("setup/tool/c")
    refuse("already shown", started.plan.built, "setup/tool", "s", started.guide.change(sha, "s"))
    second = commit(started.repo, "tool.txt", "2\n")
    started.plan.built("setup/tool", "s", started.guide.change(second, "s"))
    diff = started.plan.view()["steps"][0]["substeps"][0]["change"]["diff"]
    assert "+1" in diff and "+2" in diff


def test_a_question_waits_for_an_answer(started):
    started.plan.stuck("setup/tool", "Which port?")
    assert started.state("setup") == "stuck" and started.job() is None
    refuse("needs a note", started.say, "reply", step="setup")
    started.say("reply", step="setup", note="6007")
    job = started.guide.job()
    assert (job["note"], job["you asked"]) == ("6007", "Which port?")


def test_steps_can_be_skipped_taken_up_and_undone(started):
    started.run("setup/tool/c")
    sha = commit(started.repo, "tool.txt", "1\n")
    started.plan.built("setup/tool", "s", started.guide.change(sha, "s"))
    started.say("tick", step="setup", check="setup/look/c")
    started.say("keep", step="setup")
    started.say("skip", step="fix", note="not now")
    assert started.items()["two"] == "later" and started.plan.data["phase"] == "done"
    started.say("reopen", step="fix")
    assert started.items()["two"] == "planned" and started.state("fix") == "ready"
    started.say("start", step="fix")
    refuse("undo that one first", started.say, "undo", step="setup")
    started.run("fix/two/c")
    started.plan.built("fix/two", "s", started.guide.change(commit(started.repo, "pay.py", "x = 1\n"), "s"))
    started.say("keep", step="fix")
    assert started.items()["two"] == "solved"
    started.say("undo", step="fix", note="wrong")
    assert started.job() == "undo-step" and started.items()["two"] == "planned"
    started.plan.undone("fix")
    started.say("undo", step="setup")
    job = started.guide.job()
    assert job["commits"] == [sha] and job["undo"] == ["remove it"]
    started.plan.undone("setup")
    assert (started.state("setup"), started.state("fix")) == ("ready", "todo")


def test_a_step_can_be_changed_but_a_finished_one_cannot(started):
    started.run("setup/tool/c")
    started.plan.built("setup/tool", "s", None)
    started.say("tick", step="setup", check="setup/look/c")
    refuse("nobody asked", started.show, a_plan())
    started.say("keep", step="setup")
    started.say("change", step="fix", note="smaller")
    assert started.guide.job()["do"] == "change-step"
    refuse("finished and cannot change", started.show, broken(lambda p: p["steps"][0].update(goal="other")))
    started.show(broken(lambda p: p["steps"][1].update(goal="smaller")))
    assert (started.state("setup"), started.state("fix")) == ("done", "ready")
    assert started.plan.view()["steps"][1]["goal"] == "smaller"


def test_new_questions_keep_the_earlier_answers(planning):
    planning.ask({"questions": [QUESTIONS["questions"][0] | {"id": "port", "question": "Which port?"}]})
    view = planning.plan.view()
    assert view["phase"] == "asking" and view["answers"]["viewer"]["option"] == "Docker"
    planning.say("answers", answers={"port": {"option": "Local"}})
    assert planning.guide.job()["answers"]["port"]["option"] == "Local"


def test_work_in_the_plan_is_not_also_done_alone(planning):
    path = planning.guide.file("problems")
    data = json.loads(path.read_text(encoding="utf-8"))
    for finding in data["findings"]:
        finding["asked"] = True  # as if the person had asked for both on the page before
    path.write_text(json.dumps(data), encoding="utf-8")
    refuse("is in the plan", planning.guide.record, {"finding": "one", "act": "fix"}, "test")
    planning.show(a_plan())
    planning.say("approve")
    refuse("not possible now", planning.guide.record, {"finding": "two", "act": "fix"}, "test")
    planning.guide.record({"finding": "one", "act": "fix"}, "test")  # left out, so it can be picked on its own


def test_a_new_audit_does_not_lose_a_plan_by_accident(approved):
    refuse("being worked on", approved.guide.reset)
    approved.guide.reset(drop_plan=True)
    assert approved.plan.data["phase"] == "before" and list(approved.guide.dir.glob("plan-*.json"))  # the site stays, with an empty plan


def test_a_click_on_an_old_page_does_nothing(started):
    seen = started.state("setup")
    started.plan.stuck("setup/tool", "q")
    refuse("moved on", started.say, "skip", step="setup", seen=seen, note="n")


def test_the_tick_button_works_through_the_page(started):
    from test_guide import Page
    opened = implement("open", started.repo, "--no-browser")
    try:
        page = Page(opened.stdout.split("open at ")[1].split()[0])
        tick = {"plan": "tick", "step": "setup", "check": "setup/look/c"}
        assert page.answer(**tick, ticked=True)[0] == 200
        assert started.plan.view()["steps"][0]["substeps"][1]["checks"][0]["state"] == "ok"
        assert page.answer(**tick, ticked=False)[0] == 200
        assert started.plan.view()["steps"][0]["substeps"][1]["checks"][0]["state"] != "ok"
    finally:
        assert implement("close", started.repo).returncode == 0


@pytest.mark.parametrize("name, app", [
    ("app/main.py", True), ("web/src/App.jsx", True), ("web/index.html", True), ("vite.config.js", True), ("docs/system-prompt.md", True), ("prompts/answer.txt", True),
    ("tests/test_prompts.py", False), ("web/src/App.test.jsx", False), ("evals/judge_prompt.txt", False), ("api/eval_answers.py", False), ("README.md", False),
    ("docs/design.md", False), ("package.json", False), ("requirements-dev.txt", False), (".github/workflows/checks.yml", False), (".env.example", False), ("compose.phoenix.yaml", False)])
def test_what_counts_as_the_software_itself(name, app):
    assert of_app(name) is app


@pytest.fixture
def bug(work):
    """A plan that has to show a bug with a test, and nothing more."""
    add_bug(work.repo)
    work.guide.show_problems()
    work.ask()
    work.say("begin", scope=["two", "rounds"], calls=[])
    return work


def shown_plan(**more):
    return {"summary": "s", "steps": [{"id": "setup", "title": "Setup", "goal": "g", "substeps": [
        sub("gap", findings=["two"], files=["tests/test_a.py"]), sub("bug", findings=["rounds"], files=["tests/test_pay.py"]) | more]}]}


def test_a_bug_is_shown_by_a_test_and_never_solved(bug):
    assert [q["id"] for q in bug.plan.view()["questions"]] == ["viewer", "choice-two"]  # what the fix should do is not asked
    bug.say("answers", answers={"viewer": {"option": "Docker"}, "choice-two": {"option": "A"}})
    job = bug.guide.job()
    assert (job["scope"], job["show with a test, do not fix"]) == (["two"], ["rounds"])
    refuse("setup/bug: pay.py", bug.show, shown_plan(files=["pay.py", "tests/test_pay.py"]))
    bug.show(shown_plan())
    bug.say("approve")
    bug.say("start", step="setup")
    (bug.repo / "tests").mkdir()
    for part, name in (("gap", "test_a"), ("bug", "test_pay")):
        bug.run(f"setup/{part}/c", 1, True)
        bug.run(f"setup/{part}/c")
        bug.plan.built(f"setup/{part}", "s", bug.guide.change(commit(bug.repo, f"tests/{name}.py", "x = 1\n"), "s"))
    bug.say("keep", step="setup")
    assert bug.items() == {"one": "open", "two": "solved", "rounds": "shown"}
    better = (bug.repo / ".repo-audit/improve.md").read_text(encoding="utf-8")
    assert "**A test shows it:**" in better and "remove that mark" in better
    bug.say("undo", step="setup")
    assert bug.items()["rounds"] == "planned"


def test_a_commit_that_changes_the_software_is_refused(started):
    started.run("setup/tool/c")
    change = lambda text: started.guide.change(commit(started.repo, "pay.py", text), "s")  # noqa: E731
    refuse("changes the software itself: pay.py", started.plan.built, "setup/tool", "s", change("x = 1\n"))
    started.plan.stuck("setup/tool", "May I also change pay.py, to record the call?")
    started.say("reply", step="setup", note="yes")
    started.plan.built("setup/tool", "s", change("x = 2\n"))
    assert started.plan.view()["steps"][0]["substeps"][0]["change"]["unplanned"] == ["pay.py"]  # and the page says so


def test_files_that_the_plan_made_are_its_own(started):
    commit(started.repo, "tracing.py", "x = 1\n")
    started.run("setup/tool/c")
    started.plan.built("setup/tool", "s", started.guide.change(commit(started.repo, "tracing.py", "x = 2\n"), "s"))


def test_what_was_seen_on_the_way_is_added_to_the_report(started):
    path = started.folder / "found.json"
    path.write_text(json.dumps({"findings": [BUG | {"evidence": [{"file": "pay.py", "line": 2, "quote": "return total * 0.9"}]}]}))
    wrong = implement("found", started.repo, "--substep", "setup/tool")
    assert wrong.returncode == 2 and "quote not found" in wrong.stderr and path.is_file()
    path.write_text(json.dumps({"findings": [BUG, BUG | {"id": "docs", "area": "other", "title": "The guide is out of date → fix"}]}))
    assert implement("found", started.repo, "--substep", "setup/tool").returncode == 0 and not path.exists()
    better = (started.repo / ".repo-audit/improve.md").read_text(encoding="utf-8")
    assert 'Found while working on "tool"' in better and "## Bugs" in better and "## Other things found" in better and "out of date → fix" in better
    assert started.items()["rounds"] == "open" and started.job() == "build"  # the plan goes on as before
    started.guide.record({"finding": "rounds", "act": "no", "note": "on purpose"}, "test")
    assert "Half is always paid" not in (started.repo / ".repo-audit/improve.md").read_text(encoding="utf-8")


def test_findings_of_an_older_audit_can_be_sorted_again(planning):
    path = planning.repo / ".repo-audit/findings.json"
    data = json.loads(path.read_text())
    data["findings"][1]["area"] = "bug"
    path.write_text(json.dumps(data))
    planning.guide.add_found([BUG], "while preparing the plan")
    planning.guide.show_problems()
    job = planning.guide.job()
    assert (job["scope"], job["show with a test, do not fix"]) == (["one"], ["two"])
    assert set(planning.items()) == {"one", "two", "rounds"}  # what was found later is kept


def test_a_draft_of_an_older_version_cannot_be_approved(planning):
    planning.show(a_plan())
    data = planning.plan.data
    del data["app_checked"]  # as the version before saved it
    planning.plan.save(data)
    assert planning.plan.view()["app_checked"] is False and "may change what the software does" in (planning.repo / ".repo-audit/plan.md").read_text()
    refuse("Ask for changes first", planning.say, "approve")
    planning.say("revise", note="write it again")
    planning.show(a_plan())
    planning.say("approve")
    assert planning.plan.view()["app_checked"] is True


# ---- a clean context for each piece of work ----


@pytest.fixture
def row(planning):
    """One step with a big substep, and small ones after it."""
    big, small = {"files": ["a.py", "b.py", "c.py", "d.py"]}, {"files": ["tests/x.py"]}
    planning.show({"summary": "The whole", "left_out": {"one": "small"}, "steps": [{"id": "setup", "title": "Setup", "goal": "It runs", "substeps": [
        sub("big", findings=["two"], feature="pay-chat", **big), *(sub(f"s{i}", **small) for i in range(1, 6))]}]})
    planning.say("approve")
    planning.say("start", step="setup")
    return planning


def build(work, path, **more):
    work.run(f"{path}/c")
    work.plan.built(path, f"{path} works", work.guide.change(commit(work.repo, f"{path.split('/')[1]}.txt", "x\n"), "s"), **more)
    return work.plan.goes_on(path)


def test_the_waiting_conversation_gets_only_the_name_of_the_work(row):
    short = json.loads(implement("next", row.repo, "--wait", 0).stdout)
    assert (short["do"], short["substep"], short["title"]) == ("build", "setup/big", "big") and "step-builder" in short["how"]
    assert not {"files", "checks", "what"} & set(short)
    whole = json.loads(implement("job", row.repo).stdout)
    assert whole["files"] == ["a.py", "b.py", "c.py", "d.py"] and whole["checks"] == [{"id": "c", "label": "It works", "by": "command", "state": "open"}]
    assert (whole["goal of the plan"], whole["goal of the step"], whole["done before"]) == ("The whole", "It runs", [])
    assert whole["decisions"]["Where?"] == "Docker" and "something else" in whole["decisions"].values()


def test_a_new_helper_knows_what_the_one_before_it_learned(row):
    refuse("at most 700", row.plan.built, "setup/big", "s", None, "x" * 701)
    build(row, "setup/big", later="Phoenix runs on port 6007.")
    job = row.plan.whole(row.guide.job())
    assert job["substep"] == "setup/s1" and job["branch now"]
    assert [(b["substep"], b["result"], b["for later"], len(b["commit"])) for b in job["done before"]] == [("setup/big", "setup/big works", "Phoenix runs on port 6007.", 10)]
    assert "for later work: Phoenix runs on port 6007." in (row.repo / ".repo-audit/plan.md").read_text(encoding="utf-8")
    row.run("setup/s1/c", 1)  # a helper that stops halfway leaves its results
    assert row.plan.whole(row.guide.job())["checks"][0]["state"] == "failed"


def test_small_substeps_share_a_helper_and_big_ones_do_not(row):
    row.plan.hand_out(row.guide.job())
    assert build(row, "setup/big") == ""  # big work ends a helper
    row.plan.hand_out(row.guide.job())
    assert [build(row, f"setup/s{i}") for i in (1, 2, 3)] == ["setup/s2", "setup/s3", ""]  # three in a row, then a new one
    row.plan.hand_out(row.guide.job())
    assert build(row, "setup/s4") == "setup/s5" and build(row, "setup/s5") == ""  # then the person looks at the step
    assert row.job() is None and implement("job", row.repo).returncode == 3


def test_a_step_to_change_or_undo_goes_to_a_helper_too(row):
    for i in ("big", "s1", "s2", "s3", "s4", "s5"):
        build(row, f"setup/{i}")
    row.say("undo", step="setup")
    job = row.guide.job()
    assert row.plan.hand_out(job) == {"do": "undo-step", "step": "setup", "title": "Setup", "how": row.plan.hand_out(job)["how"]}
    assert len(row.plan.whole(job)["commits"]) == 6 and row.plan.whole(job)["goal of the step"] == "It runs"


def test_a_newer_wait_replaces_the_one_from_before_a_clear(approved):
    old = subprocess.Popen([sys.executable, SCRIPTS / "implement.py", "next", approved.repo, "--wait", "25"], stdout=subprocess.PIPE, text=True)
    beat = approved.guide.dir / "listening"
    end = time.time() + 15
    while time.time() < end and not (beat.is_file() and beat.read_text()):
        time.sleep(0.1)
    new = subprocess.Popen([sys.executable, SCRIPTS / "implement.py", "next", approved.repo, "--wait", "25"], stdout=subprocess.PIPE, text=True)
    assert json.loads(old.communicate(timeout=20)[0])["do"] == "nothing" and old.returncode == 0
    assert beat.is_file()  # the page still sees that Claude listens
    approved.say("start", step="setup")
    assert json.loads(new.communicate(timeout=20)[0])["substep"] == "setup/tool" and not beat.exists()


def resume(folder):
    done = subprocess.run([sys.executable, SCRIPTS / "resume.py"], input=json.dumps({"cwd": str(folder), "source": "clear"}), capture_output=True, text=True, timeout=20)
    assert done.returncode == 0 and not done.stderr
    return done.stdout


def test_after_a_clear_claude_hears_that_a_plan_is_under_way(work):
    assert resume(work.repo) == "" and resume(work.repo.parent) == ""  # nothing was planned yet
    work.ask()
    work.say("begin", scope=["one"], calls=[])
    (work.repo / "deep").mkdir()
    assert "repo-evals-auditor:implement" in resume(work.repo / "deep") and str(work.repo) in resume(work.repo)
    work.plan.save(work.plan.data | {"phase": "done", "closing": "bye"})
    assert resume(work.repo) == ""
    work.plan.path.write_text("{broken")
    assert resume(work.repo) == ""


def test_two_helpers_never_work_on_the_same_job(row):
    assert "careful" not in row.plan.hand_out(row.guide.job())
    row.plan.take(row.guide.job())  # the helper reads its job; then the person types /clear, and `next` runs again
    assert "wait for it" in row.plan.hand_out(row.guide.job())["careful"]
    data = row.plan.data
    data["helper"]["at"] -= 3600
    row.plan.save(data)
    assert "given out twice" in row.plan.hand_out(row.guide.job())["careful"]
    row.plan.stuck("setup/big", "What now?")
    row.say("reply", step="setup", note="try the other way")
    assert "careful" not in row.plan.hand_out(row.guide.job())  # the answer makes it a new try
    row.run("setup/big/c")
    assert "wait for it" in row.plan.hand_out(row.guide.job())["careful"]
    build(row, "setup/big")
    assert "careful" not in row.plan.hand_out(row.guide.job())


# ---- the diagrams of a plan ----


SYSTEMS = [{"id": "pay", "files": ["pay.py"]}, {"id": "web", "files": ["web.py"]}]


def test_the_diagrams_are_shown_with_the_plan(planning):
    planning.show(a_plan())
    assert [p["id"] for p in planning.plan.view()["diagram"]["pieces"]] == ["new-setup", "new-fix"]
    assert faults(drawn(a_plan()), a_plan(), SYSTEMS) == []


@pytest.mark.parametrize("change, message", [
    (lambda d: d["pieces"][0].update(kind="magic"), "'kind' is one of"),
    (lambda d: d["pieces"][0].update(id="pay"), "not the id of a system"),
    (lambda d: d["pieces"][0].update(by="setup/nothing"), "'by' is the substep that adds it"),
    (lambda d: d["pieces"][0].update(name="n" * 60), "lacks 'name' of at most 44"),
    (lambda d: d["pieces"].append({"id": "alone", "name": "n", "kind": "data", "about": "a", "by": "setup/tool"}), "no link says what it is connected to"),
    (lambda d: d["links"][0].update(to="moon"), "no system or piece 'moon'"),
    (lambda d: d["links"][0].update({"from": "web"}), "joins a piece with a system"),
    (lambda d: d["links"][0].update(what=""), "lacks 'what'"),
    (lambda d: d["links"][0].update(by="later"), "'by' is the substep that makes it"),
    (lambda d: d["links"].__delitem__(slice(1, None)), "it touches pay.py, but no link"),
    (lambda d: (d["pieces"].pop(0), d["links"].pop(0)), "step setup: nothing in the diagrams"),
    (lambda d: d["pieces"].extend(d["pieces"] * 8), "at most 14 pieces"),
    (lambda d: d["links"].append("text"), "an object with its fields"),
    (lambda d: d["pieces"][0].update(about="uses sk-ant-" + "a1B2" * 8), "looks like a secret"),
    (lambda d: d.pop("links"), "a list of 'links'"),
])
def test_diagrams_that_do_not_fit_the_plan_are_refused(change, message):
    diagram = drawn(a_plan())
    change(diagram)
    assert message in "; ".join(faults(diagram, a_plan(), SYSTEMS))


def test_a_piece_that_is_there_already_needs_no_substep():
    diagram = drawn(a_plan())
    diagram["pieces"].append({"id": "logs", "name": "Logs", "kind": "viewer", "about": "a", "exists": True})
    diagram["links"].append({"from": "pay", "to": "logs", "by": "fix/two", "what": "errors"})
    assert faults(diagram, a_plan(), SYSTEMS) == []


def test_a_plan_is_not_shown_without_its_diagrams(planning):
    (planning.folder / "plan.json").write_text(json.dumps(a_plan()))
    refuse("diagram.json", planning.plan.show)
    assert planning.plan.data["phase"] == "planning"


def test_the_person_can_ask_for_the_diagrams_of_an_older_plan(started):
    data = started.plan.data
    del data["diagram"]  # as the version before saved it
    started.plan.save(data)
    (started.folder / "diagram.json").unlink()
    assert started.plan.view()["diagram"] is None
    started.say("draw")
    assert started.job() == "draw" and started.plan.view()["draw"]
    refuse("diagram.json is missing", started.plan.show_diagram)
    (started.folder / "diagram.json").write_text(json.dumps(drawn(a_plan())))
    started.plan.show_diagram()
    assert started.job() == "build" and started.plan.view()["diagram"] and not started.plan.view()["draw"]


def test_the_page_knows_when_claude_last_gave_a_sign(started):
    before = started.guide.seen()
    assert abs(before - time.time()) < 60
    started.plan.save(started.plan.data)
    assert started.guide.seen() >= before


# ---- an audit that is asked for on the page ----


def ask_audit(work, act="run", **more):
    work.guide.record({"audit": act, **more}, "page")


def handed(work):
    """What `next` prints, as the page then shows it."""
    done = implement("next", work.repo, "--wait", 0)
    return json.loads(done.stdout) if done.returncode == 0 else None


@pytest.fixture
def empty(repo):  # noqa: F811
    """The site on a repository without an audit. `kept` has the audit that Claude makes later."""
    audit, kept = repo / ".repo-audit", {}
    for name in ("map.json", "findings.json"):
        kept[name] = (audit / name).read_text()
        (audit / name).unlink()
    assert "no audit here yet" in implement("open", repo, "--no-browser").stdout
    work = Work.__new__(Work)
    work.repo, work.guide, work.folder, work.kept = repo, Guide(repo), audit / "implement", kept
    work.plan = work.guide.plan
    return work


def make_audit(work):
    """What the audit skill does with the scripts."""
    work.guide.reset()
    for name, text in work.kept.items():
        (work.repo / ".repo-audit" / name).write_text(text)
    work.guide.show_problems()


def test_the_first_audit_is_started_on_the_page(empty):
    assert empty.guide.state()["phase"] == "none" and empty.plan.view()["phase"] == "before" and handed(empty) is None
    refuse("no audit yet", empty.say, "begin", scope=["one"], calls=[])
    refuse("no audit was asked for", ask_audit, empty, "cancel")
    ask_audit(empty, note="only the payments")
    refuse("under way already", ask_audit, empty)
    ask_audit(empty, "cancel")
    assert handed(empty) is None
    ask_audit(empty, note="only the payments")
    job = handed(empty)
    assert (job["do"], job["note"]) == ("audit", "only the payments") and "--no-browser" in job["how"]
    refuse("begun the audit already", ask_audit, empty, "cancel")
    assert handed(empty)["do"] == "audit"  # a conversation that stopped here gets it again

    make_audit(empty)
    seen = empty.guide.bundle()
    # The implement skill opened the site, so the run goes on by itself, with the usual scope. The person can still change it.
    assert empty.plan.data["phase"] == "asking" and empty.job() == "questions" and not seen["state"].get("asked") and not seen["state"]["full"]
    assert empty.plan.data["scope"] == ["two"] and seen["plan"]["whole"]  # what has a low priority waits
    empty.say("scope")
    assert empty.plan.data["phase"] == "audit"
    assert seen["report"].startswith("# Repository audit") and abs(seen["audited"] - time.time()) < 60


def test_a_new_audit_keeps_the_earlier_reports(work):
    ask_audit(work)
    refuse("about to start", work.say, "begin", scope=["one"], calls=[])
    assert handed(work)["do"] == "audit"
    work.guide.reset()
    (kept,) = (work.repo / ".repo-audit/earlier").iterdir()
    assert {f.name for f in kept.iterdir()} == {"report.md", "improve.md", "findings.json"}
    assert work.plan.data["phase"] == "before" and work.guide.bundle()["report"] == "" and work.job() is None
    refuse("not ready yet", work.say, "begin", scope=["one"], calls=[])
    refuse("under way already", ask_audit, work)


def test_findings_of_the_audit_before_are_not_shown_as_new(work):
    work.guide.reset()  # and then the new audit is interrupted, so findings.json is still the old one
    old = work.repo / ".repo-audit/findings.json"
    __import__("os").utime(old, (time.time() - 60,) * 2)
    assert "no audit here yet" in implement("open", work.repo, "--no-browser").stdout
    assert work.guide.state()["phase"] == "none"


def test_a_plan_under_way_is_put_aside_only_if_the_person_says_so(approved):
    refuse("can be put aside", ask_audit, approved)
    ask_audit(approved, drop=True)
    approved.guide.reset()  # without --drop-plan: the person said it on the page
    assert approved.plan.data["phase"] == "before" and list(approved.guide.dir.glob("plan-*.json"))
    assert "plan.md" in {f.name for d in (approved.repo / ".repo-audit/earlier").iterdir() for f in d.iterdir()}


def test_no_audit_while_claude_works_on_files(started):
    refuse("working on something else", ask_audit, started, drop=True)
    started.run("setup/tool/c")
    started.plan.built("setup/tool", "done", None)
    ask_audit(started, drop=True)  # now it is the person's turn
    assert started.job() == "audit"


def test_the_audit_skill_opens_the_same_site(repo):  # noqa: F811
    findings, opened = repo / ".repo-audit/findings.json", lambda *more: guide("open", repo, "--no-browser", *more).stdout
    kept, own = findings.read_text(), Guide(repo)
    findings.unlink()
    assert "no audit here yet. Begin it with --new" in opened() and own.plan.view()["phase"] == "before"
    opened("--new")
    assert own.state()["phase"] == "map" and own.plan.view()["phase"] == "before"
    assert "not finished here. It began on 20" in opened() and own.state()["phase"] == "map"  # going on loses nothing
    findings.write_text(kept)
    own.show_problems()
    assert own.plan.data["phase"] == "audit"

    before = (repo / ".repo-audit/guide/problems.json").read_text()
    assert "shows the audit of 20" in opened() and (repo / ".repo-audit/guide/problems.json").read_text() == before
    assert not (repo / ".repo-audit/earlier").exists()  # an audit is not repeated because the site was opened
    own.record({"audit": "run", "note": "only payments"}, "page")
    assert "asked for an audit on the page" in opened() and own.job()["note"] == "only payments"


def test_the_audit_skill_opens_the_browser(repo, monkeypatch):  # noqa: F811
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    open_audit(Guide(repo), browser=True)
    assert len(opened) == 1 and opened[0] == Guide(repo).address()


def test_an_audit_from_before_the_site_is_shown_on_it(repo):  # noqa: F811
    own = Guide(repo)
    own.reset()
    own.show_problems()
    own.plan.path.unlink()  # as an older version of the plugin left it
    assert "shows the audit of" in guide("open", repo, "--no-browser").stdout and own.plan.data["phase"] == "audit"


def test_an_audit_is_only_an_audit_until_a_plan_is_started(work):
    assert work.guide.job(ahead=False) is None and guide("next", work.repo, "--wait", 0).returncode == 3
    assert handed(work)["do"] == "questions"  # the implement skill prepares them while the person reads
    refuse("only reads", work.guide.record, {"feature": "chat", "act": "start", "good": "It is right"}, "page")
    work.say("begin", scope=["one"], calls=[])
    assert json.loads(guide("next", work.repo, "--wait", 0).stdout)["do"] == "questions"


def test_the_audit_command_hands_out_a_step_in_a_few_words_too(started):
    assert "step-builder" in json.loads(guide("next", started.repo, "--wait", 0).stdout)["how"]


def test_the_review_of_one_feature_has_no_plan(work):
    guide("open", work.repo, "--data", "--no-browser")
    assert work.plan.data is None and work.guide.state()["mode"] == "data"  # an empty plan is not in its way
    assert "shows the audit of" in guide("open", work.repo, "--no-browser").stdout and work.plan.data["phase"] == "audit" and work.guide.state()["mode"] == "audit"
    work.guide.reset(evaluating=True)
    assert work.plan.data is None


def test_a_review_of_one_feature_is_not_an_audit(repo):  # noqa: F811
    (repo / ".repo-audit/findings.json").write_text('{"findings": []}')
    own = Guide(repo)
    guide("open", repo, "--new", "--evaluate", "--no-browser")
    assert "not finished here" in guide("open", repo, "--no-browser").stdout and own.plan.data is None
    own.show_problems()
    assert "only the review of one AI feature" in guide("open", repo, "--no-browser").stdout and own.plan.data is None


def test_a_plan_under_way_stays_when_its_feature_is_reviewed(approved):
    guide("open", approved.repo, "--evaluate", "--no-browser")
    assert approved.plan.data["phase"] == "work"


def test_after_a_clear_claude_hears_of_an_audit_from_the_page(empty):
    assert resume(empty.repo) == ""
    ask_audit(empty)
    assert "repo-evals-auditor:implement" in resume(empty.repo)  # this audit is the first part of the full run
    empty.guide.reset()
    assert "repo-evals-auditor:implement" in resume(empty.repo)
    empty.guide.update(full=False)
    assert "repo-evals-auditor:audit" in resume(empty.repo)  # only an audit was wanted
    empty.guide.update(full=True)
    make_audit(empty)
    assert "repo-evals-auditor:implement" in resume(empty.repo)  # the first run goes on with the plan
    empty.say("scope")
    assert resume(empty.repo) == ""
