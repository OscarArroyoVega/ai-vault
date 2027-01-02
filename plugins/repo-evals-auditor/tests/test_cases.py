import json
import subprocess
import sys
import time

import pytest

from test_guide import guide, job, page, plan, problems, repo  # noqa: F401  (fixtures)

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parents[1] / "scripts"))
import store  # noqa: E402
from cases import Bad, Feature, interval, lines, mask, rewrite  # noqa: E402

GUARD = __import__("pathlib").Path(__file__).parents[1] / "scripts/guard.py"
FIELDS = ("input", "output", "model", "version", "cost", "time", "error", "request_id")
# An eval that calls "good" answers those that contain what was expected.
EVAL = '''import argparse, json
p = argparse.ArgumentParser(); p.add_argument("--cases"); p.add_argument("--out"); p.add_argument("--recorded", action="store_true")
a = p.parse_args(); rows = [json.loads(l) for l in open(a.cases)]
assert all("verdict" not in r and "why" not in r and ("output" in r) == a.recorded for r in rows)
with open(a.out, "w") as f:
    for r in rows:
        out = r["output"] if a.recorded else ("right" if len(r["input"]) % 2 else "wrong")
        f.write(json.dumps({"id": r["id"], "passed": r["expected"] in out, "output": out}) + "\\n")
'''


def observed(repo, **fields):
    call = {"id": "pay-chat", "name": "Pay chat", "system": "pay", "file": "pay.py", "line": 1, "quote": "def refund(total):",
            "fields": {f: {"state": "missing"} for f in FIELDS} | fields}
    (repo / ".repo-audit/observe.json").write_text(json.dumps({"summary": "s", "calls": [call]}))
    return guide("observe", repo)


def export(repo, rows, name="pay-chat"):
    path = repo / f".repo-audit/export/{name}.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


@pytest.fixture
def feature(repo):  # noqa: F811
    feature = Feature(repo, "pay-chat")
    feature.update(name="Pay chat", file="pay.py", line=1, quote="def refund(total):", good="g", made=False, state="ready", since=1, note="")
    return feature


def judge_all(feature, verdict=lambda c: "pass"):
    while now := feature.now():
        if now["step"] == "judge":
            feature.judge(now["case"]["id"], verdict(now["case"]), "because")
        else:
            feature.decide(now["case"]["id"], {**now["case"], "expected": "right", "clean": True})


def test_personal_data_is_masked_and_dates_stay():
    text = mask("Ana ana.b@mail.example +34 612 34 56 78, IBAN ES91 2100 0418 4502 0005 1332, 10.0.0.7, sk-ant-REDACTED")
    for gone in ("ana.b", "612", "2100", "10.0.0.7", "abcdefghijklmnop"):
        assert gone not in text
    kept = "On 2026-12-27 21:30, or 27/12/2026, 2 tickets for 45.50, order 12345"
    assert mask(kept) == kept


def test_an_import_draws_a_random_sample_and_failures_apart(feature):
    rows = [{"input": f"q{i}", "output": "a", "request_id": i, "signals": ["thumbs_down"] if i >= 270 else []} for i in range(300)]
    path = export(feature.repo, rows + rows[:5])
    assert feature.take(path) == {"read": 300, "normal": 40, "failure": 20, "skipped": 0}
    assert not path.exists()  # it held the personal data
    assert len({c["id"] for c in feature.cases()}) == 60
    assert all(c["signals"] for c in feature.cases() if c["pool"] == "failure")
    with pytest.raises(Bad, match="line 1"):
        feature.take(export(feature.repo, [{"input": "x"}]))


def test_old_answers_are_deleted_with_their_labels_but_examples_stay(feature):
    feature.take(export(feature.repo, [{"input": "q1", "output": "a"}, {"input": "q2", "output": "b"}]))
    judge_all(feature)
    path = feature.file("cases.jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["imported"] = time.time() - 31 * 86400
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert [c["id"] for c in feature.cases()] == [rows[1]["id"]]
    assert {x["case"] for x in feature.labels()} == {rows[1]["id"]}
    assert len(feature.examples()) == 2


def test_one_case_in_ten_comes_back_without_its_label(feature):
    feature.take(export(feature.repo, [{"input": f"q{i}", "output": "a"} for i in range(25)]))
    judge_all(feature)
    view = feature.view()
    assert (view["judged"], view["again"], view["same"]) == (25, 2, 2)


def test_a_conversation_stays_on_one_side_and_judging_comes_first(feature):
    feature.take(export(feature.repo, [{"input": f"q{i}", "output": "a", "conversation": i // 4} for i in range(40)]))
    first = feature.now()["case"]["id"]
    with pytest.raises(Bad, match="moved on"):
        feature.decide(first, {})
    with pytest.raises(Bad, match="what is wrong"):
        feature.judge(first, "fail", "")
    feature.file("suggested.jsonl").write_text(json.dumps({"case": first, "verdict": "fail", "reason": "r"}) + "\n")
    assert "suggested" not in feature.now()
    feature.judge(first, "pass", "")
    assert feature.now()["suggested"]["verdict"] == "fail"
    with pytest.raises(Bad, match="personal data"):
        feature.decide(first, {"input": "q", "expected": "e"})
    judge_all(feature)
    sides = {}
    for e in feature.examples():
        sides.setdefault(e["group"], set()).add(e["split"])
    assert all(len(s) == 1 for s in sides.values()) and {"tuning", "test"} == set().union(*sides.values())


def test_the_interval_is_wide_for_few_cases():
    low, high = interval(43, 50)
    assert (round(low, 2), round(high, 2)) == (0.74, 0.93)
    assert interval(5, 5)[0] < 0.6


def test_from_observing_to_a_scored_eval(repo, problems):  # noqa: F811
    page = problems  # noqa: F811
    assert "quote not found" in observed(repo, model={"state": "recorded", "file": "pay.py", "line": 2, "quote": "log(model)"}).stderr
    assert observed(repo).returncode == 0
    guide("open", repo, "--evaluate", "--no-browser")
    page.answer(observe="pay-chat")
    assert job(repo) == {"do": "plan", "finding": "record-pay-chat", "note": ""}
    plan(repo, "record-pay-chat")
    assert job(repo) == 3

    assert page.answer(feature="pay-chat", act="start")[0] == 400  # what is a good answer?
    assert page.answer(feature="pay-chat", act="start", good="It is right")[0] == 200
    assert job(repo)["do"] == "collect"
    script = repo / ".repo-audit/export/pay-chat.py"
    script.parent.mkdir()
    script.write_text("print('hi')")
    command = ("--feature", "pay-chat", "--file", ".repo-audit/export/pay-chat.py")
    assert "--says" in guide("script", repo, "reads the log", *command, "--", "python3", "x y.py").stderr  # how would the person know that it worked?
    shown = guide("script", repo, "reads the log", *command, "--says", "45 answers saved", "--", "python3", "x y.py")
    assert shown.returncode == 0, shown.stderr
    assert page.data()["features"][0]["script"]["command"] == "python3 'x y.py'"
    assert "run the script first" in page.answer(feature="pay-chat", act="ran")[1]["error"]
    export(repo, [{"input": "q" * (i + 1), "output": "right" if i % 3 else "bad", "signals": [] if i % 3 else ["error"]} for i in range(45)])
    assert page.answer(feature="pay-chat", act="ran")[0] == 200
    judge_all(Feature(repo, "pay-chat"), lambda c: "pass" if c["output"] == "right" else "fail")

    assert page.answer(feature="pay-chat", act="evaluate")[0] == 200  # nothing to run yet, so it becomes a problem to plan
    assert job(repo)["finding"] == "eval-pay-chat"
    (repo / "run_eval.py").write_text(EVAL)
    command = ("--feature", "pay-chat", "--label", "first", "--", sys.executable, "run_eval.py")
    ran = guide("evaluate", repo, *command)
    assert ran.returncode == 0, ran.stderr
    assert "qq" not in ran.stdout  # Claude sees totals, not test cases
    view = page.data()["features"][0]
    run = view["runs"][0]
    assert run["grader"]["pass"]["agree"] == run["grader"]["pass"]["total"] and run["disagree"] == []
    assert run["scores"]["normal"]["total"] + run["scores"].get("failure", {"total": 0})["total"] == view["examples"]["test"]
    committed = (repo / "evals/pay-chat/test.jsonl").read_text()
    assert len(committed.splitlines()) == view["examples"]["test"]

    shown = json.loads(guide("examples", repo, "--feature", "pay-chat").stdout)
    assert shown["test"]["total"] == view["examples"]["test"]
    assert len((repo / shown["read"]).read_text().splitlines()) == view["examples"]["tuning"]
    (repo / ".gitignore").write_text("*.jsonl\n")
    assert "git ignores this" in guide("evaluate", repo, *command[:3], "again", *command[4:]).stdout
    (repo / "down.py").write_text(EVAL.replace('"passed": r["expected"] in out', '"error": "no key"'))
    assert "there is no score" in guide("evaluate", repo, *command[:-1], "down.py").stderr

    page.answer(feature="pay-chat", act="evaluate")
    plan(repo, "eval-pay-chat")
    assert job(repo) | {"command": 0} == {"feature": "pay-chat", "good": "It is right", "file": "pay.py", "line": 1, "do": "evaluate", "command": 0}
    missed = run["results"][0]["id"]
    assert page.answer(feature="pay-chat", act="miss", case=missed)[0] == 200
    after = page.data()["features"][0]
    assert after["examples"]["test"] == view["examples"]["test"] - 1  # it cannot measure its own fix
    assert guide("evaluate", repo, *command[:-2], sys.executable, "-c", "raise SystemExit('no key')").stderr.count("no key") == 1
    assert guide("done", repo, "bye").returncode == 0
    better = (repo / ".repo-audit/improve.md").read_text()
    assert "Pay chat fails" in better and "Found by the eval" in better  # nobody fixes the app here
    assert f"- Pay chat: {run['scores']['normal']['passed']} of {run['scores']['normal']['total']} in normal use" in better


def test_recorded_answers_stay_out_of_the_conversation(feature):
    def denied(tool, **given):
        event = {"tool_name": tool, "cwd": str(feature.repo), "tool_input": given}
        ran = subprocess.run([sys.executable, GUARD], input=json.dumps(event), capture_output=True, text=True, check=True)
        return "deny" in ran.stdout
    cases = f"{feature.repo}/.repo-audit/cases/pay-chat/cases.jsonl"
    assert denied("Read", file_path=cases) and denied("Bash", command="cat .repo-audit/cases/pay-chat/cases.jsonl")
    assert denied("Read", file_path=".repo-audit/export/pay-chat.jsonl")
    assert not denied("Read", file_path=".repo-audit/export/pay-chat.py") and not denied("Bash", command="ls")
    feature.update(draft=1)  # the person asked for a first version, which needs the texts too
    assert not denied("Read", file_path=cases)
    feature.update(draft=None)
    assert denied("Read", file_path=cases)
    feature.update(suggest=1)
    assert not denied("Read", file_path=cases) and denied("Bash", command="cat .repo-audit/export/pay-chat.jsonl")


def example(name, split="test", verdict="pass", **more):
    return {"id": name, "input": f"question {name} about {name}", "output": "a", "context": "", "expected": "right", "verdict": verdict, "why": "", "split": split,
            "side": split, "group": name, "pool": "normal", "source": "production", "version": "", "approved": "2026-12-01"} | more


def approve(feature, *examples):
    feature.file("examples.jsonl").write_text("".join(json.dumps(e) + "\n" for e in examples), encoding="utf-8")


def test_a_dataset_is_checked_for_what_spoils_a_score(feature):
    many = [example(f"case{i}", verdict="fail" if i < 6 else "pass") for i in range(24)]
    approve(feature, *many, example("t", "tuning"))
    assert feature.validate() == []
    approve(feature, *many, example("t", "tuning", input=many[3]["input"].upper() + "!"), example("copy", input=many[5]["input"] + " now"),
            example("mail", expected="write to ana@shop.example"), example("empty", expected=" "), example("made", source="made"))
    found = {r["text"].split(":")[0]: (r["level"], r["cases"]) for r in feature.validate()}
    assert found["Test examples whose question is also, or almost, a tuning example"] == ("error", ["case3"])
    assert found["Test examples that are nearly copies of another one, and so count double"] == ("warning", ["case5", "copy"])
    assert found["Examples with something that looks like an email, a long number or a secret"] == ("error", ["mail"])
    assert found["Examples without a question, or without what a good answer does"] == ("error", ["empty"])
    assert found["LLM-generated questions"][0] == "warning" and len(found) == 5
    approve(feature, example("only"))
    assert [r["text"].split(":")[0] for r in feature.validate()] == ["Test examples", "Test examples that show a bad answer"]


def test_an_approved_example_can_be_corrected_or_taken_out(feature):
    approve(feature, example("one"), example("two", "tuning"))
    text = {"input": "q", "output": "o", "expected": "better", "clean": True}
    with pytest.raises(Bad, match="personal data"):
        feature.change("one", text | {"clean": False}, "")
    with pytest.raises(Bad, match="needs the input"):
        feature.change("one", text | {"expected": ""}, "")
    feature.change("one", text | {"split": "tuning", "verdict": "fail"}, "")
    assert (feature.examples()[0]["expected"], feature.examples()[0]["split"], feature.examples()[0]["verdict"]) == ("better", "test", "pass")
    with pytest.raises(Bad, match="say why"):
        feature.change("two", None, "")
    feature.change("two", None, "a copy")
    assert [e["id"] for e in feature.examples()] == ["one"] and feature.view()["removed"] == 1


@pytest.mark.parametrize("tool, asked", [("PowerShell", {"command": "Get-Content .repo-audit\\cases\\pay-chat\\cases.jsonl"}), ("Bash", {"command": "cat .repo-audit/export/pay-chat.jsonl"})])
def test_recorded_answers_stay_out_of_every_shell(feature, tool, asked):
    event = {"tool_name": tool, "tool_input": asked, "cwd": str(feature.repo)}
    done = subprocess.run([sys.executable, GUARD], input=json.dumps(event), capture_output=True, text=True)
    assert '"deny"' in done.stdout
    hooks = json.loads((GUARD.parents[1] / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"]
    assert tool in hooks[0]["matcher"].split("|")


def test_quotes_in_any_language_are_found(repo):  # noqa: F811
    (repo / "precio.py").write_text('PRECIO = "5 € por día"\n', encoding="utf-8")
    path = repo / ".repo-audit/findings.json"
    data = json.loads(path.read_text())
    data["findings"][0] |= {"title": "El precio → fijo", "evidence": [{"file": "precio.py", "line": 1, "quote": 'PRECIO = "5 € por día"'}]}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    checked = subprocess.run([sys.executable, GUARD.with_name("check_findings.py"), path, "--repo", repo], capture_output=True, text=True, encoding="utf-8")
    assert checked.returncode == 0, checked.stdout
    subprocess.run([sys.executable, GUARD.with_name("build_report.py"), path.parent], check=True, capture_output=True)
    assert "El precio → fijo" in (path.parent / "report.md").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="other systems let a file be replaced while it is read")
def test_a_file_that_is_being_read_can_still_be_replaced(tmp_path):
    import threading
    path = tmp_path / "state.json"
    store.write(path, {"n": 1})
    reader = path.open()
    threading.Timer(0.3, reader.close).start()
    store.write(path, {"n": 2})
    assert store.read(path) == {"n": 2} and [p.name for p in tmp_path.iterdir()] == ["state.json"]


def test_rare_line_characters_in_an_answer_do_not_cut_its_row(tmp_path):
    rows = [{"id": "a", "output": "one\u2028two\x85three"}, {"id": "b", "output": "x"}]
    rewrite(tmp_path / "rows.jsonl", rows)
    assert lines(tmp_path / "rows.jsonl") == rows
