"""The implementation plan: its questions, its form, and who may do what and when."""
import json
import subprocess
import sys

import pytest

from test_guide import commit, guide, page, repo  # noqa: F401  (fixtures)

SCRIPTS = __import__("pathlib").Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from cases import Bad  # noqa: E402
from guide import Guide  # noqa: E402

FIELDS = ("input", "output", "model", "version", "cost", "time", "error", "request_id")
OPTIONS = [{"label": "Docker", "effect": "x"}, {"label": "Local", "effect": "y"}]
QUESTIONS = {"questions": [{"id": "viewer", "question": "Where?", "why": "w", "recommended": 0, "options": OPTIONS}], "skipped": {"texts": "nothing private"}}


def implement(*args):
    return subprocess.run([sys.executable, SCRIPTS / "implement.py", *map(str, args)], capture_output=True, text=True, timeout=30, encoding="utf-8")


def sub(name="one", who="claude", by="command", **more):
    return {"id": name, "title": name, "who": who, "what": "w", "checks": [{"id": "c", "label": "It works", "by": by}]} | more


def a_plan(**more):
    return {"summary": "s", "steps": [
        {"id": "setup", "title": "Setup", "goal": "g", "substeps": [sub("tool", installs=["tool==1.2"], undo="remove it"), sub("look", "you", "you")]},
        {"id": "fix", "title": "Fix", "goal": "g", "substeps": [sub("two", findings=["two"], files=["pay.py"], feature="pay-chat")]}],
        "left_out": {"one": "small"}} | more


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
    assert "Run the audit skill first" in implement("open", repo, "--no-browser").stderr
    findings.write_text(kept)
    opened = implement("open", repo, "--no-browser")
    assert opened.returncode == 0 and "Nobody checked yet" in opened.stdout
    asked = implement("next", repo, "--wait", 0)
    assert json.loads(asked.stdout)["do"] == "questions"
    assert "No plan yet" in implement("show", repo).stdout
    base = opened.stdout.split("open at ")[1].split("#")[0]
    from test_guide import WEB
    for name, kind in (("plan.js", "text/javascript"), ("plan.css", "text/css")):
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


def test_a_problem_in_the_plan_is_not_also_solved_alone(planning):
    refuse("is in the plan", planning.guide.record, {"finding": "one", "act": "fix"}, "test")
    planning.show(a_plan())
    planning.say("approve")
    refuse("not possible now", planning.guide.record, {"finding": "two", "act": "fix", "option": "A"}, "test")
    planning.guide.record({"finding": "one", "act": "fix"}, "test")  # left out, so it can be picked on its own


def test_a_new_audit_does_not_lose_a_plan_by_accident(approved):
    refuse("being worked on", approved.guide.reset)
    approved.guide.reset(drop_plan=True)
    assert approved.plan.data is None and list(approved.guide.dir.glob("plan-*.json"))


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
