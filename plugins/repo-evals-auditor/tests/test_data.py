"""The data: what an LLM generates in the first run and how it is marked, and how people then check it, correct it and add to it."""
import copy
import json

import pytest

from test_cases import export, feature, judge_all  # noqa: F401  (fixtures)
from test_guide import commit, guide, page, problems, repo  # noqa: F401  (fixtures)
from test_phoenix import server, span  # noqa: F401  (fixtures)
from test_plan import a_plan, implement, planning, refuse, sub, work  # noqa: F401  (fixtures)

import phoenix  # noqa: E402  (the scripts are on the path through the imports above)
from asks import unclear  # noqa: E402
from cases import MARK, Bad, Feature, lines  # noqa: E402
from sheets import Sheet  # noqa: E402

EXAMPLES = [{"text": "a", "answer": "Right", "because": "x"}, {"text": "b", "answer": "Wrong", "because": "y"}]
LIST = {"task": "list", "why": "It is the answer key.", "from": ["Rules"], "to": ["Test"], "wrong": "The test is wrong too.",
        "steps": ["Open the list.", "Judge each row."], "examples": EXAMPLES, "expert": "a lawyer"}
LOOK = {"task": "look", "why": "Later steps read it.", "from": ["One question"], "to": ["Examples"], "wrong": "They are empty.", "steps": ["Ask.", "Read."], "see": ["Your question"]}
LABEL = LIST | {"task": "label", "good": "It is right."}
ROWS = [{"id": f"r{i}", "title": f"Row {i}", "show": {"The rule": f"rule {i}", "Key words": "k"}} for i in range(3)]


def rows(**changes):
    """The list of the plan, with other key words in some rows."""
    out = copy.deepcopy(ROWS)
    for row in out:
        row["show"]["Key words"] = changes.get(row["id"], "k")
    return {"id": "words", "title": "Key words", "question": "Do they fit?", "file": "tests/words.json", "rows": out}


@pytest.fixture
def listing(planning):  # noqa: F811
    """A plan of an older version, under way, at the part where the person checks a list."""
    plan = a_plan()
    planning.show(plan)
    planning.say("approve")
    plan["steps"][0]["substeps"][1] = sub("look", "you", guide=LIST, checks=[{"id": "c", "label": "All rows are right", "by": "data", "needs": "rows"}])
    planning.plan.save({k: v for k, v in planning.plan.data.items() if k != "first"} | {"plan": plan})
    planning.say("start", step="setup")
    planning.run("setup/tool/c")
    planning.plan.built("setup/tool", "s", None)
    (planning.repo / "tests").mkdir()
    commit(planning.repo, "tests/words.json", "[]")
    return planning


def mark(work, row, verdict, note=""):  # noqa: F811
    work.guide.record({"list": "words", "act": "mark", "row": row, "verdict": verdict, "note": note}, note)


# ---- the guide ----


@pytest.mark.parametrize("base, change, message", [
    (LIST, {"why": ""}, "'why'"), (LIST, {"steps": ["one"]}, "'steps'"), (LIST, {"wrong": None}, "'wrong'"), (LIST, {"from": []}, "'from'"),
    (LIST, {"examples": EXAMPLES[:1]}, "'examples'"), (LIST, {"expert": None}, "'expert'"), (LOOK, {"see": []}, "'see'"), (LIST, {"task": "read"}, "'task'"),
    (LOOK, {"open": [{"label": "x", "url": "javascript:alert(1)"}]}, "'open'"), (LIST, {"minutes": "ten"}, "'minutes'"), (LABEL, {}, "'feature'"),
])
def test_a_guide_says_why_what_and_where(base, change, message):
    assert message in " ".join(unclear(base | change, {}))


def test_good_guides_and_a_missing_one():
    assert not unclear(LIST, {}) and not unclear(LOOK, {}) and not unclear(LABEL, {"feature": "pay-chat"})
    assert unclear(None, {}) and not unclear({"task": "other", "why": "w", "steps": ["Push."]}, {})


def test_a_part_of_the_person_needs_a_guide(planning):  # noqa: F811
    plan = a_plan()
    del plan["steps"][0]["substeps"][1]["guide"]
    refuse("setup/look: a part of the person needs a 'guide'", planning.show, plan)
    plan["steps"][0]["substeps"][1] = sub("look", "you", checks=[{"id": "c", "label": "l", "by": "data", "needs": "rows"}])
    refuse("its guide has the task 'list'", planning.show, plan)


# ---- a list that the person checks ----


def test_a_list_is_made_ready_checked_and_corrected(listing):
    assert listing.job() == "prepare" and listing.plan.view()["steps"][0]["substeps"][1]["making"] == "prepare"
    refuse("needs the 'list'", listing.plan.prepared, "setup/look", {}, None)
    refuse("which does not exist", listing.plan.prepared, "setup/look", {"list": rows() | {"file": "gone.json"}}, None)
    listing.plan.prepared("setup/look", {"list": rows()}, None)
    assert listing.job() is None  # the person's turn
    refuse("say what is wrong", mark, listing, "r0", "fail")
    refuse("no row is marked", listing.guide.record, {"list": "words", "act": "correct"}, "")
    mark(listing, "r0", "pass")
    mark(listing, "r1", "fail", "it should say z")
    mark(listing, "r2", "unsure")
    check = listing.plan.view()["steps"][0]["substeps"][1]["checks"][0]
    assert check["state"] != "ok" and "1 to correct" in check["value"]
    listing.guide.record({"list": "words", "act": "correct"}, "")
    job = listing.guide.job()
    assert job["do"] == "correct-list"
    assert "it should say z" in json.dumps(listing.plan.whole(job))
    refuse("correcting this list", mark, listing, "r0", "pass")
    refuse("did not change: Row 1", listing.plan.prepared, "setup/look", {"list": rows()}, None)
    change = listing.guide.change(commit(listing.repo, "tests/words.json", "[1]"), "s")
    listing.plan.prepared("setup/look", {"list": rows(r1="z")}, change)
    assert listing.plan.data["parts"]["setup/look"]["change"]["unplanned"] == []
    view = Sheet(listing.repo, "words").view()
    assert [(r["mark"] or {}).get("verdict") for r in view["rows"]] == ["pass", None, "unsure"]  # only the changed row is judged again
    assert view["rows"][1]["was"] == {"The rule": "rule 1", "Key words": "k", "You said": "it should say z"}
    mark(listing, "r1", "pass")
    assert listing.state("setup") == "review"  # what nobody could tell waits for the specialist, and does not stop the plan


def test_a_list_is_a_beta_until_a_specialist_checked_it(listing):
    listing.plan.prepared("setup/look", {"list": rows()}, None)
    listing.guide.record({"list": "words", "act": "draft"}, "")
    assert listing.guide.job()["do"] == "draft"
    sheet = Sheet(listing.repo, "words")
    mark(listing, "r0", "fail", "no")
    with pytest.raises(Bad, match="known row"):
        sheet.draft([{"case": "gone", "verdict": "pass", "reason": "x"}])
    assert sheet.draft([{"case": r["id"], "verdict": "pass", "reason": "x"} for r in ROWS]) == 2
    assert sheet.mark_of(sheet.data, "r0")["verdict"] == "fail"  # Claude never replaces what a person said
    assert listing.guide.pending() == [{"tab": "list", "id": "words", "name": "Key words", "done": 0, "total": 3, "claude": 2, "llm": 3, "expert": "a lawyer"}]
    assert "Key words: 3 of 3 LLM-generated, 2 judged only by an LLM, 0 checked by a lawyer" in listing.plan.index(listing.plan.data)
    listing.guide.record({"role": "specialist"}, "")
    for row in ROWS:
        mark(listing, row["id"], "pass")
    assert listing.guide.pending() == [] and "Waits for a specialist" not in listing.plan.index(listing.plan.data)


def test_an_undone_step_puts_its_list_aside_with_the_verdicts(listing):
    listing.plan.prepared("setup/look", {"list": rows()}, None)
    listing.guide.record({"list": "words", "act": "draft"}, "")
    for row in ROWS:
        mark(listing, row["id"], "pass")
    assert listing.job() is None and listing.plan.view()["steps"][0]["substeps"][1]["making"] == ""  # nothing is left for Claude
    listing.say("undo", step="setup")
    listing.plan.undone("setup")
    assert listing.guide.pending() == [] and Sheet(listing.repo, "words").path.is_file()


def test_the_commands_for_a_list_work_and_an_old_plan_gets_its_guide(listing):
    data = listing.plan.data  # a plan of an older version: no guide, and the person ticks the check
    part = data["plan"]["steps"][0]["substeps"][1]
    del part["guide"]
    part["checks"][0] = {"id": "c", "label": "l", "by": "you"}
    listing.plan.save(data)
    assert listing.job() == "prepare"
    path = listing.folder / "prepared.json"
    path.write_text(json.dumps({"list": rows()}))
    assert "needs a 'guide'" in implement("prepared", listing.repo, "--substep", "setup/look").stderr and path.is_file()
    path.write_text(json.dumps({"guide": LIST, "list": rows(), "project": "my app"}))
    ran = implement("prepared", listing.repo, "--substep", "setup/look")
    assert ran.returncode == 0 and not path.exists(), ran.stderr
    view = listing.plan.view()
    part = view["steps"][0]["substeps"][1]
    assert view["project"] == "my app" and part["guide"]["task"] == "list" and part["list"] == "words" and not part["making"]
    refuse("the person's turn", listing.plan.stuck, "setup/look", "?")
    listing.say("tick", step="setup", check="setup/look/c")
    assert listing.state("setup") == "review"


# ---- answers of an AI call ----


def filled(feature, n=6, **more):  # noqa: F811
    feature.take(export(feature.repo, [{"input": f"question number {i}", "output": "a"} | more for i in range(n)]))
    return [c["id"] for c in feature.cases()]


def verdicts(ids, **more):
    return [{"case": i, "verdict": "pass", "reason": "r", "expected": "e"} | more for i in ids]


def test_claude_makes_a_first_version_and_people_come_later(feature):  # noqa: F811
    ids = filled(feature)
    feature.judge(first := feature.now()["case"]["id"], "fail", "mine")
    rest = [i for i in ids if i != first]
    with pytest.raises(Bad, match="what a good answer does"):
        feature.draft(verdicts(rest, expected=""))
    assert feature.draft(verdicts([first, *rest[1:]]) + [{"case": rest[0], "verdict": "unsure", "reason": "r"}]) == 5
    assert feature.said()[first]["note"] == "mine"  # a person's word stays
    assert feature.levels() == {"claude": 4, "developer": 0, "specialist": 0}
    feature.decide(first, {"input": "q", "output": "a", "expected": "e", "clean": True})
    assert feature.now() == {"step": "judge", "case": next(c for c in feature.cases() if c["id"] == rest[0])}  # Claude was not sure
    feature.judge(rest[0], "pass", "")
    feature.decide(rest[0], None)
    now = feature.now()  # then the developer may check what Claude labelled
    assert now["step"] == "review" and now["before"]["by"] == "claude"
    with pytest.raises(Bad, match="none of these"):
        feature.draft(verdicts(ids))


def test_a_first_version_is_no_longer_asked_for_once_people_judged_all(feature):  # noqa: F811
    filled(feature, 2)
    feature.update(draft=1)
    feature.judge(feature.now()["case"]["id"], "unsure", "")
    assert feature.info["draft"]
    feature.judge(feature.now()["case"]["id"], "unsure", "")
    assert feature.info["draft"] is None  # so Claude may not read the answers any more


def test_answers_of_real_users_need_a_person_before_git(feature):  # noqa: F811
    feature.draft(verdicts(filled(feature)))
    assert any("no person read" in r["text"] for r in feature.validate() if r["level"] == "error")
    with pytest.raises(Bad, match="no person read them"):
        feature.publish()
    assert not (feature.repo / "evals").exists()  # refused before anything was written
    feature.confirm_clean()
    feature.publish()
    text = "".join(p.read_text() for p in (feature.repo / "evals/pay-chat").glob("*.jsonl"))
    assert '"checked": "claude"' in text and "clean" not in text  # git keeps who checked it


def test_a_specialist_confirms_corrects_and_takes_out(feature):  # noqa: F811
    filled(feature)
    judge_all(feature)
    assert feature.now() is None and len(feature.examples()) == 6
    for verdict in ("pass", "fail", "unsure"):
        now = feature.now("specialist")
        assert now["step"] == "review" and now["before"]["by"] == "developer"
        feature.review(now["case"]["id"], verdict, "it is not" if verdict == "fail" else "", {**now["case"], "expected": "better", "clean": True}, "specialist")
    assert feature.levels() == {"claude": 0, "developer": 3, "specialist": 2}  # what nobody can judge is no example
    assert feature.view("specialist")["unseen"] == 3
    checked = [e for e in feature.examples() if e["checked"] == "specialist"]
    assert {e["verdict"] for e in checked} == {"pass", "fail"} and all(e["expected"] == "better" for e in checked)


def test_a_later_change_by_a_developer_needs_the_specialist_again(feature):  # noqa: F811
    filled(feature, 2)
    judge_all(feature)
    now = feature.now("specialist")
    text = {**now["case"], "expected": "e", "clean": True}
    feature.review(now["case"]["id"], "pass", "", text, "specialist")
    assert feature.levels()["specialist"] == 1
    feature.review(now["case"]["id"], "pass", "", text, "developer")
    assert feature.levels()["specialist"] == 0 and len(feature.unseen("specialist")) == 2


def test_a_verdict_can_be_taken_back_and_the_side_stays(feature):  # noqa: F811
    filled(feature, 8)
    first = feature.now()["case"]["id"]
    feature.judge(first, "pass", "")
    feature.reopen(first)
    assert (feature.now()["step"], feature.now()["case"]["id"]) == ("judge", first)
    judge_all(feature)
    with pytest.raises(Bad, match="an example already"):
        feature.reopen(first)
    side = next(e["side"] for e in feature.examples() if e["id"] == first)
    feature.change(first, None, "a copy")
    feature.reopen(first)
    judge_all(feature)
    assert next(e["side"] for e in feature.examples() if e["id"] == first) == side  # taking it out does not draw the lot again


def test_an_optional_ai_call_can_be_skipped(feature):  # noqa: F811
    feature.update(state="script", script={"command": "x"})
    feature.drop()
    assert not feature.file("feature.json").exists()
    feature.update(name="Pay chat", file="pay.py", line=1, quote="q", good="g", made=False, state="ready", since=1, note="")
    filled(feature)
    judge_all(feature)
    feature.update(state="script")
    feature.drop()
    assert feature.info["state"] == "ready" and len(feature.examples()) == 6  # what was judged stays


def test_a_link_and_facts_of_a_call_are_kept_if_they_are_harmless(feature):  # noqa: F811
    filled(feature, 1, trace="http://127.0.0.1:6006/redirects/spans/1", facts={"model": "m", "user": "ana@mail.example"})
    case = feature.cases()[0]
    assert case["trace"].endswith("/1") and case["facts"]["model"] == "m" and "ana" not in case["facts"]["user"]
    filled(feature, 2, trace="javascript:alert(1)", facts="no")
    assert sum("trace" in c for c in feature.cases()) == 1


def test_first_versions_go_through_the_page_and_the_command(feature, problems):  # noqa: F811
    filled(feature)
    guide("open", feature.repo, "--evaluate", "--no-browser")
    page = problems
    path = feature.repo / ".repo-audit/suggested/pay-chat.jsonl"
    path.parent.mkdir()
    path.write_text("".join(json.dumps(r) + "\n" for r in verdicts([c["id"] for c in feature.cases()])))
    assert "did not ask" in guide("drafted", feature.repo, "--feature", "pay-chat").stderr
    asked = page.answer(feature="pay-chat", act="draft")
    assert asked[0] == 200, asked
    assert json.loads(guide("next", feature.repo, "--wait", 0).stdout)["do"] == "draft"
    assert "6 verdicts" in guide("drafted", feature.repo, "--feature", "pay-chat").stdout and not path.exists()
    assert "did not ask" in guide("drafted", feature.repo, "--feature", "pay-chat").stderr
    assert page.answer(feature="pay-chat", act="clean")[0] == 200
    assert page.answer(role="specialist")[0] == 200
    data = page.data()
    assert data["role"] == "specialist" and data["features"][0]["now"]["step"] == "review"
    assert data["pending"][0] | {"expert": ""} == {"tab": "review", "id": "pay-chat", "name": "Pay chat", "done": 0, "total": 6, "claude": 6, "llm": 0, "expert": ""}
    assert page.answer(role="boss")[0] == 400


# ---- recorded calls, for the page only ----


def test_recorded_calls_are_readable_and_only_from_this_computer(server):  # noqa: F811
    talk = {"llm.model_name": "m", "llm.input_messages.0.message.role": "system", "llm.input_messages.0.message.content": "Be kind",
            "llm.input_messages.1.message.role": "user", "llm.input_messages.1.message.contents.0.message_content.text": "Hello",
            "llm.output_messages.0.message.role": "assistant", "llm.output_messages.0.message.tool_calls.0.tool_call.function.name": "search"}
    server.spans = [span(**talk) | {"context": {"span_id": "ab12"}}, span(status="ERROR", message="too slow", **{"input.value": "q"}), span(kind="CHAIN", **{"input.value": "no"})]
    got = phoenix.calls(server.url, "my app")
    first, second = sorted(got["calls"], key=lambda c: c["error"])
    assert [m["text"] for m in first["input"]] == ["Be kind", "Hello"] and first["output"][0]["text"] == "[uses search]"
    assert first["link"] == f"{server.url}/redirects/spans/ab12" and first["facts"]["Model"] == "m"
    assert second["error"] == "too slow" and second["input"] == [{"role": "", "text": "q"}] and second["link"] == ""
    assert "no project" in phoenix.calls(server.url, "other")["problem"]
    assert "on this computer" in phoenix.calls("https://phoenix.example.com", "x")["problem"]
    assert phoenix.calls("", "")["calls"] == [] and "Is Phoenix running" in phoenix.calls("http://127.0.0.1:9", "x")["problem"]
