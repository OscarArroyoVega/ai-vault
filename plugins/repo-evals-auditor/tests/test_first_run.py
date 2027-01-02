"""The first run: an LLM generates the data, everything is built in one go, and nobody can take that data for real data."""
import json
import sys

import pytest

from test_cases import EVAL, export, feature  # noqa: F401  (fixtures)
from test_data import LIST, ROWS, mark, rows
from test_guide import commit, guide, page, problems, repo  # noqa: F401  (fixtures)
from test_plan import a_plan, planning, refuse, sub, work  # noqa: F401  (fixtures)

from cases import CARD, MARK, Bad, Feature, lines, rewrite  # noqa: E402
from sheets import Sheet  # noqa: E402

MADE = {"what": "30 invented questions", "good": "It is right.", "expert": "a lawyer"}
COUNTED = [{"id": "test", "label": "Enough examples", "by": "data", "needs": "examples", "at_least": 10}]


def generated(n=30, bad=9, start=0):
    """Questions with words of their own, so that none is nearly a copy of another."""
    return [{"input": " ".join(f"{w}{i}" for w in ("may", "return", "this", "lamp", "today")) + "x" * (i % 2), "output": "wrong" if i < start + bad else "right", "expected": "right", "verdict": "fail" if i < start + bad else "pass",
             "reason": "r", "answer": "llm" if i < start + bad else "app"} for i in range(start, start + n)]


def first_plan():
    plan = a_plan()
    plan["steps"][0]["substeps"].pop()  # nobody has to look at anything
    plan["steps"].insert(1, {"id": "data", "title": "Examples", "goal": "g", "substeps": [sub("made", feature="pay-chat", llm_data=MADE, checks=COUNTED)]})
    return plan


def write(repo, rows, name="pay-chat", more=()):  # noqa: F811
    path = repo / f".repo-audit/generated/{name}.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return guide("generate", repo, "--feature", name, *more)


@pytest.fixture
def running(planning):  # noqa: F811
    planning.show(first_plan())
    planning.say("approve", all=True)
    return planning


# ---- the plan ----


@pytest.mark.parametrize("change, message", [
    (lambda p: p["steps"][0]["substeps"].append(sub("check", "you", guide=LIST, checks=[{"id": "c", "label": "l", "by": "you"}])), "nobody labels or checks data during the first run"),
    (lambda p: p["steps"][1]["substeps"][0].pop("llm_data"), "so it needs 'llm_data'"),
    (lambda p: p["steps"][1]["substeps"][0].update(llm_data={"what": "x", "expert": "y"}), "'llm_data' lacks 'good'"),
    (lambda p: p["steps"][1]["substeps"][0].update(llm_data="examples"), "belongs to a part of Claude"),
])
def test_a_first_run_says_where_an_llm_makes_the_data(planning, change, message):  # noqa: F811
    plan = first_plan()
    change(plan)
    refuse(message, planning.show, plan)


def test_one_approval_runs_every_step(running):
    assert running.state("setup") == "doing" and running.guide.job()["substep"] == "setup/tool"  # the first step began by itself
    running.run("setup/tool/c")
    running.plan.built("setup/tool", "s", None)
    assert (running.state("setup"), running.state("data")) == ("done", "doing")
    refuse("there are none yet", running.plan.built, "data/made", "s", None)
    made = write(running.repo, generated())
    assert made.returncode == 0, made.stderr
    assert "lamp" not in made.stdout and not (running.repo / ".repo-audit/generated/pay-chat.jsonl").exists()
    running.plan.built("data/made", "s", None)
    assert (running.state("data"), running.state("fix")) == ("done", "doing")
    running.run("fix/two/c")
    running.plan.built("fix/two", "s", running.guide.change(commit(running.repo, "pay.py", "def refund(total):\n    return total\n"), "s"))
    job = running.guide.job()
    assert job["do"] == "close"
    (waits,) = job["data that people still have to check, say this in the summary"]
    assert (waits["llm"], waits["claude"], waits["done"], waits["expert"]) == (30, 30, 0, "a lawyer")
    index = (running.repo / ".repo-audit/plan.md").read_text(encoding="utf-8")
    assert "(LLM-generated data)" in index and "30 of 30 LLM-generated" in index


def test_generated_data_that_is_too_little_or_too_much_alike_is_written_again(running):
    running.run("setup/tool/c")
    running.plan.built("setup/tool", "s", None)
    same = [r | {"input": f"May I return the lamp I bought {i} days ago?"} for i, r in enumerate(generated(6, 2))]
    assert "also, or almost, a tuning example" in write(running.repo, same).stdout  # Claude hears it at once, without the questions
    refuse("not good enough yet: Enough examples", running.plan.built, "data/made", "s", None)
    again = json.loads(write(running.repo, generated(), more=["--replace"]).stdout)["recorded as LLM-generated"]
    assert (again["added"], again["replaced"]) == (30, 6) and len(Feature(running.repo, "pay-chat").cases()) == 30
    running.plan.built("data/made", "s", None)
    assert running.state("fix") == "doing"


def test_what_a_person_checked_is_never_replaced(feature):  # noqa: F811
    feature.generate(generated(5, 2))
    now = feature.now()
    feature.review(now["case"]["id"], "pass", "", {**now["case"], "expected": "right", "clean": True}, "developer")
    assert feature.generate(generated(5, 2, 10), replace=True)["replaced"] == 4
    assert len(feature.examples()) == 6 and now["case"]["id"] in {e["id"] for e in feature.examples()}


def test_the_run_stops_for_a_check_that_is_not_green(planning):  # noqa: F811
    plan = first_plan()
    plan["steps"][1]["substeps"].append(sub("score", feature="pay-chat", checks=[{"id": "scored", "label": "A first score", "by": "data", "needs": "scored"}]))
    planning.show(plan)
    planning.say("approve", all=True)
    planning.run("setup/tool/c")
    planning.plan.built("setup/tool", "s", None)
    write(planning.repo, generated())
    planning.plan.built("data/made", "s", None)
    planning.plan.built("data/score", "no key for the model", None)
    assert planning.state("data") == "review" and planning.state("fix") == "todo"  # the person decides
    planning.say("waive", step="data", check="data/score/scored", note="later")
    assert planning.state("fix") == "doing"


def test_the_run_can_be_paused_and_does_not_redo_what_was_undone(running):
    running.say("pause")
    running.run("setup/tool/c")
    running.plan.built("setup/tool", "s", None)
    assert running.state("setup") == "review"
    running.say("all")
    assert (running.state("setup"), running.state("data")) == ("done", "doing")
    write(running.repo, generated())
    running.say("pause")
    running.plan.built("data/made", "s", None)
    running.say("undo", step="data")
    running.plan.undone("data")
    assert running.state("data") == "ready" and running.job() is None


def test_step_by_step_is_still_possible(planning):  # noqa: F811
    planning.show(first_plan())
    planning.say("approve")
    assert planning.state("setup") == "ready" and planning.job() is None


def test_a_list_from_the_run_is_checked_and_corrected_after_it(planning):  # noqa: F811
    plan = a_plan()
    plan["steps"][0]["substeps"] = [sub("tool", llm_data={"what": "3 pairs of rule and words", "expert": "a lawyer"})]
    planning.show(plan)
    planning.say("approve", all=True)
    planning.run("setup/tool/c")
    refuse("Record its rows", planning.plan.built, "setup/tool", "s", None)
    (planning.repo / "tests").mkdir()
    commit(planning.repo, "tests/words.json", "[]")
    planning.plan.listed("setup/tool", rows())
    planning.plan.built("setup/tool", "s", None)
    assert planning.guide.pending()[0] | {"expert": ""} == {"tab": "list", "id": "words", "name": "Key words", "done": 0, "total": 3, "claude": 0, "llm": 3, "expert": ""}
    for i, row in enumerate(ROWS):
        mark(planning, row["id"], "pass" if i else "fail", "" if i else "the limit is missing")
    planning.say("pause")
    planning.plan.save(planning.plan.data | {"phase": "done", "closing": "bye"})
    planning.guide.record({"list": "words", "act": "correct"}, "")
    job = planning.guide.job()
    assert (job["do"], job["list"], len(job["all rows"]), job["wrong rows"][0]["what the person said"]) == ("correct-rows", "words", 3, "the limit is missing")
    path = planning.repo / ".repo-audit/suggested/words.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(rows(r0="k and limit")))
    done = guide("listed", planning.repo, "--list", "words")
    assert done.returncode == 0, done.stderr
    assert Sheet(planning.repo, "words").view()["count"] == {"pass": 2, "fail": 0, "unsure": 0, "open": 1} and planning.job() is None


# ---- the label of each example, and of the whole dataset ----


def test_generated_examples_carry_their_label_into_git(feature):  # noqa: F811
    assert feature.generate(generated())["added"] == 30
    feature.publish()
    folder = feature.repo / "evals/pay-chat"
    kept = [r for name in ("test", "tuning") for r in lines(folder / f"{name}.jsonl")]
    assert len(kept) == 30 and {r["label"] for r in kept} == {"LLM-generated, judged by an LLM, not checked by a person"} and {r["source"] for r in kept} == {"llm"}
    assert list(kept[0])[:2] == ["id", "label"]
    card = (folder / CARD).read_text(encoding="utf-8")
    assert card.startswith(MARK) and "LLM-GENERATED FIRST VERSION" in card and "| LLM-generated | 30 |" in card and "In 9 of them an LLM also wrote the answer" in card

    now = feature.now()  # a person checks one: who wrote it stays, who checked it changes
    feature.review(now["case"]["id"], now["before"]["verdict"], "r", {**now["case"], "expected": "right", "clean": True}, "specialist")
    assert [e["label"] for e in feature.view()["approved"] if e["checked"] == "specialist"] == ["LLM-generated, checked by a specialist"]
    assert feature.headline() == "30 of 30 examples are LLM-generated. People checked 1 of 30, and a specialist 1 of 30."
    (folder / CARD).write_text("our own words")
    feature.publish()
    assert (folder / CARD).read_text() == "our own words"  # a file of the project stays


@pytest.mark.parametrize("change, message", [({"answer": None}, "who wrote the output"), ({"verdict": "unsure"}, "pass or fail"), ({"expected": ""}, "line 1 needs")])
def test_a_generated_example_says_everything(feature, change, message):  # noqa: F811
    with pytest.raises(Bad, match=message):
        feature.generate([generated(1)[0] | change])
    assert not feature.examples()


def test_generated_examples_need_a_request(feature, problems):  # noqa: F811
    guide("open", feature.repo, "--data", "--no-browser")
    assert "nobody asked" in write(feature.repo, generated(3, 1)).stderr
    assert problems.answer(feature="pay-chat", act="generate", note="more about refunds")[0] == 200
    job = json.loads(guide("next", feature.repo, "--wait", 0).stdout)
    assert (job["do"], job["note"], job["there are"]["test"]) == ("generate", "more about refunds", 0)
    assert write(feature.repo, generated(3, 1)).returncode == 0
    assert "nobody asked" in write(feature.repo, generated(3, 1, 5)).stderr
    assert problems.data()["features"][0]["sources"] == {"llm": 3, "person": 0, "existing": 0, "production": 0}


def test_what_older_versions_called_made_is_llm_generated(feature):  # noqa: F811
    feature.generate(generated(3, 1))
    for name in ("cases", "examples"):
        rewrite(feature.file(f"{name}.jsonl"), [r | {"source": "made"} for r in lines(feature.file(f"{name}.jsonl"))])
    assert feature.sources()["llm"] == 3 and all(c["source"] == "llm" for c in feature.cases())


def test_scores_of_generated_and_real_questions_never_mix(feature):  # noqa: F811
    feature.generate(generated())
    feature.take(export(feature.repo, [{"input": "real " + "y" * i, "output": "right", "signals": []} for i in range(12)]))
    while (now := feature.now())["step"] != "review":  # the generated ones come back later, for a check
        if now["step"] == "judge":
            feature.judge(now["case"]["id"], "pass", "")
        else:
            feature.decide(now["case"]["id"], {**now["case"], "expected": "right", "clean": True})
    feature.write_own({"input": "May I return a gift?", "expected": "right", "clean": True}, "developer")
    (feature.repo / "run_eval.py").write_text(EVAL)
    run = feature.evaluate([sys.executable, "run_eval.py"], "first", 30)
    test = [e for e in feature.examples() if e["split"] == "test"]
    counted = {k: sum(e["source"] == s for e in test) for k, s in (("llm", "llm"), ("normal", "production"), ("added", "person"))}
    assert {k: s["total"] for k, s in run["scores"].items()} == {k: n for k, n in counted.items() if n}
    assert run["sources"]["llm"] == counted["llm"] and run["data"].startswith("30 of 43 examples are LLM-generated")
    assert sum(g["total"] for g in run["grader"].values()) + run["tuning"]["total"] == 42  # the use case without an answer cannot check the grader
    assert feature.view()["good_rate"]["total"] == 12  # only real users say how often the software is right


# ---- what people add ----


def test_a_person_adds_a_use_case(feature, problems):  # noqa: F811
    guide("open", feature.repo, "--data", "--no-browser")
    add = lambda **e: problems.answer(feature="pay-chat", act="add", example={"input": "May I?", "expected": "Yes", "clean": True} | e)  # noqa: E731
    assert add(expected="")[0] == 400 and add(clean=False)[0] == 400 and add(output="No")[0] == 400  # an answer needs a verdict
    assert add()[0] == 200 and "already" in add()[1]["error"]
    assert add(output="No", verdict="fail", why="It is allowed")[0] == 200
    bare, full = Feature(feature.repo, "pay-chat").examples()
    assert (bare["source"], bare["verdict"], bare["answer"], full["verdict"]) == ("person", "", "none", "fail")
    with pytest.raises(Bad, match="no answer to judge"):
        feature.review(bare["id"], "fail", "x", bare | {"clean": True}, "specialist")
    feature.review(bare["id"], "pass", "", bare | {"clean": True}, "specialist")
    assert next(e for e in feature.examples() if e["id"] == bare["id"])["verdict"] == ""
    assert feature.levels()["specialist"] == 1


def test_real_answers_and_earlier_datasets_join_what_is_there(feature, problems):  # noqa: F811
    feature.generate(generated(3, 1))
    guide("open", feature.repo, "--data", "--no-browser")
    assert problems.answer(feature="pay-chat", act="more")[0] == 400  # there is no script to run again
    for origin in ("existing", "production"):
        assert problems.answer(feature="pay-chat", act="collect", **{"from": origin})[0] == 200
        job = json.loads(guide("next", feature.repo, "--wait", 0).stdout)
        assert (job["do"], job["from"]) == ("collect", origin)
        feature.update(state="ready")
    feature.take(export(feature.repo, [{"input": f"old {i}", "output": "a", "expected": "b", "source": "existing"} for i in range(50)]))
    cases = [c for c in feature.cases() if c["source"] == "existing"]
    assert len(cases) == 50 and cases[0]["expected"] == "b"  # somebody chose them already, so no sample is drawn


def test_opening_the_data_says_what_is_there_without_a_text(running):
    empty = guide("open", running.repo, "--data", "--no-browser").stdout
    assert "There is no data here yet" in empty and "under way" in empty
    running.run("setup/tool/c")
    running.plan.built("setup/tool", "s", None)
    write(running.repo, generated())
    told = guide("open", running.repo, "--data", "--no-browser").stdout
    assert "LLM-GENERATED FIRST VERSION" in told and "lamp" not in told
