"""The plan that turns an audit into tracing, tests, datasets and evals: steps, substeps and checks.

It does not change what the software does. A problem in the software itself is at most shown by a test that is
expected to fail; fixing it is left to the person, with the improvement report.

The plan lives in .repo-audit/guide/plan.json, and its readable index in .repo-audit/plan.md.
A check turns green for one of three reasons, never because Claude says so:
    command   a command was run through implement.py and gave the right result
    you       the person ticked it on the page
    data      it is counted from the answers, examples and lists that were judged

The plan is the first run: an LLM generates the data, so that everything can be built at once, and the data is marked as such.
People check it afterwards, on the Data tab. If the person approves the whole run, each step starts by itself once every check of
the one before is green. Anything else stops and waits for them.

A part that is the person's has a guide, see asks.py. In plans of older versions they also label and check data.
"""
import re
import time
from pathlib import Path

from asks import DATA, unclear
from cases import Bad, Feature, features
from check_findings import for_app
from diagram import faults
from find_llm_calls import redact
from scan_repo import EVAL_PATH, TEST_DIR, TEST_FILE
from sheets import Sheet
from store import read, write

ID = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
# Asked in every plan, or left out with a reason that the person sees.
ALWAYS = {"viewer": "where the recorded calls are looked at (Phoenix in Docker, Phoenix as a local program, or one that already runs)",
          "texts": "whether questions and answers are recorded in full, masked or not at all"}
WHO, BY = ("claude", "you"), ("command", "you", "data")
# What can be counted for one AI feature. The value says whether the check needs a number to reach.
COUNTS = {"good": False, "judged": True, "examples": True, "bad": True, "valid": False, "grader": True, "scored": False, "rows": False}
MADE = ("good", "judged", "examples", "bad", "valid")  # these count data, so the substep says who made it
GREEN = ("ok", "waived")
OLD_DRAFT = "An older version of this plugin made this plan, and it may change what the software does."
MOST_STEPS, MOST_CHECKS = 8, 35  # a longer plan is not finished; the rest waits for a next one
IN_A_ROW, LATER = 3, 700  # small substeps that one helper may do, and the characters it may leave for the next helpers
HELPED, AT_WORK = ("build", "prepare", "correct-list", "change-step", "undo-step"), 20 * 60  # the jobs for a helper, and how long it may be silent at work
# Documents, and the lists and settings of tools. They do not decide what the software does.
BESIDE = re.compile(r"(^|/)(docs?|\.github|\.gitlab|\.circleci|\.vscode)/|\.(md|rst|txt|lock|sum|mod)$|(^|/)(\.git\w+|\.env\.(example|sample|template)|LICENSE|Makefile|"
                    r"package(-lock)?\.json|pnpm-lock\.yaml|pyproject\.toml|setup\.cfg|Pipfile|Cargo\.toml|Gemfile|tox\.ini|pytest\.ini|(docker-)?compose[^/]*\.ya?ml)$", re.I)


def of_app(name: str) -> bool:
    """Whether a file can change what the software does. A prompt does, wherever it is kept."""
    if TEST_FILE.search(name) or TEST_DIR.search(name) or EVAL_PATH.search(name):
        return False
    return "prompt" in name.lower() or not BESIDE.search(name)


def measure(feature: Feature, needs: str, least: int) -> tuple[bool, str]:
    """Whether the data of a feature is far enough, and how far it is."""
    if not feature.file("feature.json").is_file():
        return False, "not started"
    if needs == "good":
        return bool(feature.info.get("good")), ""
    if needs == "valid":
        report = feature.validate()
        errors = sum(r["level"] == "error" for r in report)
        return bool(feature.examples()) and not errors, f"{errors} to correct" if errors else "" if feature.examples() else "no examples yet"
    view = feature.view()
    if needs in ("grader", "scored"):
        run = (view["runs"] or [None])[-1]
        if needs == "scored":
            return bool(run and run.get("scores")), "" if run else "no run yet"
        agree, total = (sum(k[x] for k in run["grader"].values()) for x in ("agree", "total")) if run else (0, 0)
        return total > 0 and agree * 100 >= least * total, f"{agree} of {total}" if total else "no run yet"
    got = {"judged": view["judged"], "examples": view["examples"]["test"], "bad": view["verdicts"]["fail"]}[needs]
    return got >= least, f"{got} of {least}" if got < least else str(got)


class Plan:
    """The plan of one repository. `guide` gives the folder, the findings and their states."""

    def __init__(self, guide):
        self.guide, self.path = guide, guide.file("plan")

    @property
    def data(self) -> dict | None:
        return read(self.path)

    def need(self, *phases: str) -> dict:
        data = self.data
        if data is None:
            raise Bad("no implementation was started here; run implement.py open first")
        if phases and data["phase"] not in phases:
            raise Bad(f"this is not possible now: the plan is at {data['phase']!r}, and this needs {' or '.join(phases)}")
        return data

    def save(self, data: dict) -> None:
        write(self.path, data)
        if data.get("plan"):
            (self.guide.audit / "plan.md").write_text(self.index(data), encoding="utf-8")

    def start(self) -> None:
        """Begin at the audit. While there is none to read, the plan waits for it."""
        data, phase = self.data, "audit" if self.guide.file("problems").is_file() else "before"
        if data and data["phase"] == "before":
            self.save(data | {"phase": phase, "since": time.time()})
        elif data is None:
            self.save({"phase": phase, "since": time.time(), "scope": [], "calls": [], "note": "", "questions": None, "skipped": {},
                       "answers": {}, "plan": None, "steps": {}, "parts": {}})

    def archive(self, force: bool) -> None:
        """Make room for a new audit, but never lose work that is under way by accident."""
        data = self.data
        if data is None:
            return
        if data["phase"] == "work" and not force:
            raise Bad("a plan is being worked on here. Finish it, or add --drop-plan to put it aside")
        if data.get("plan"):
            write(self.path.with_name(f"plan-{time.strftime('%Y%m%d-%H%M%S')}.json"), data)
        self.path.unlink()

    # ---- the questions --------------------------------------------------------

    def findings(self) -> dict:
        return {f["id"]: f for f in read(self.guide.file("problems"), {}).get("findings", [])}

    def calls(self) -> dict:
        found = {c["id"]: c["name"] for c in (read(self.guide.file("observe")) or {}).get("calls", [])}
        return found | {f.id: f.info["name"] for f in features(self.guide.repo) if f.id not in found}

    def questions(self, data: dict) -> list:
        """Claude's questions, and the choices the audit already found for the gaps in the plan."""
        findings, items = self.findings(), self.guide.items()
        chosen = [q for q in data["questions"] or [] if q.get("finding") in (None, *data["scope"])]
        return chosen + [{"id": f"choice-{key}", "finding": key, "why": findings[key]["why"], "given": items.get(key, {}).get("option")} | findings[key]["choice"]
                         for key in data["scope"] if findings.get(key, {}).get("choice") and not for_app(findings[key])]

    def show_questions(self) -> None:
        data = self.need("audit", "asking", "planning", "work")
        if data["phase"] == "work" and not any(s["state"] == "replanning" for s in data["steps"].values()):
            raise Bad("nobody asked for a change of the plan; use stuck to ask something during a step")
        got = read(self.guide.audit / "implement/questions.json") or {}
        asked, skipped, errors, ids = got.get("questions") or [], got.get("skipped") or {}, [], set()
        for q in asked:
            name, options = q.get("id"), q.get("options") or []
            if not ID.fullmatch(name or "") or name in ids or name.startswith("choice-"):
                errors.append(f"{name}: needs its own id of small letters, digits and hyphens, not starting with 'choice-'")
            ids.add(name)
            errors += [f"{name}: lacks {k!r}" for k in ("question", "why") if not str(q.get(k) or "").strip()]
            if not 2 <= len(options) <= 4 or not all(o.get("label") and o.get("effect") for o in options) or len({o.get("label") for o in options}) != len(options):
                errors.append(f"{name}: needs 2 to 4 different options, each with label and effect")
            elif q.get("recommended") not in range(len(options)):
                errors.append(f"{name}: 'recommended' is the place of the option you advise, from 0")
            if q.get("finding") and q["finding"] not in self.findings():
                errors.append(f"{name}: there is no problem {q['finding']!r}")
        before = {q["id"] for q in data["questions"] or []}
        errors += [f"ask {k!r}, {what}, or give the reason under 'skipped'" for k, what in ALWAYS.items()
                   if k not in ids | before and not str(skipped.get(k) or data["skipped"].get(k) or "").strip()]
        if errors:
            raise Bad("the questions cannot be shown yet:\n" + "\n".join(errors))
        # Later questions come on top of the earlier ones, whose answers stay.
        data["questions"] = [q for q in data["questions"] or [] if q["id"] not in ids] + asked
        data["skipped"] |= skipped
        data["answers"] = {k: v for k, v in data["answers"].items() if k not in ids}
        if data["phase"] in ("planning", "work"):
            data |= {"back": data["phase"], "phase": "asking", "since": time.time()}
        self.save(data)

    # ---- the plan -----------------------------------------------------------------

    def errors(self, plan: dict, data: dict) -> list[str]:
        out, findings, calls, names = [], self.findings(), self.calls(), set()
        text = lambda x, k, most=0: isinstance(x.get(k), str) and x[k].strip() and (not most or len(x[k]) <= most)  # noqa: E731
        steps = plan.get("steps") or []
        if not text(plan, "summary"):
            out.append("the plan lacks a 'summary'")
        if plan.get("viewer") and not re.fullmatch(r"https?://[\w.:\[\]-]+(/[\w./-]*)?", str(plan["viewer"])):
            out.append("'viewer' is the address of Phoenix, such as http://127.0.0.1:6006")
        if plan.get("project") is not None and not text(plan, "project", 100):
            out.append("'project' is the name of the project in Phoenix that holds the recorded calls")
        new = data["phase"] == "planning"
        if not 1 <= len(steps) <= (MOST_STEPS if new else 12):
            out.append(f"a plan has 1 to {MOST_STEPS} steps")
        elif steps[0].get("id") != "setup":
            out.append("the first step is the one with id 'setup'")
        if new and (many := sum(len(p.get("checks") or []) for s in steps for p in s.get("substeps") or [])) > MOST_CHECKS:
            out.append(f"the plan has {many} checks, and at most {MOST_CHECKS} can be followed. Join small substeps, and move what can wait to 'left_out', for a next plan")
        solved, served, fixes = set(), set(), []
        for step in steps:
            name = step.get("id")
            if not ID.fullmatch(name or "") or name in names:
                out.append(f"{name}: each step needs its own id of small letters, digits and hyphens")
            names.add(name)
            out += [f"{name}: lacks {k!r}" + (f" of at most {most} characters" if most else "") for k, most in (("title", 60), ("goal", 0)) if not text(step, k, most)]
            parts, seen = step.get("substeps") or [], set()
            if not 1 <= len(parts) <= 8:
                out.append(f"{name}: a step has 1 to 8 substeps")
            for part in parts:
                path = f"{name}/{part.get('id')}"
                if not ID.fullmatch(part.get("id") or "") or part["id"] in seen:
                    out.append(f"{path}: each substep needs its own id")
                seen.add(part.get("id"))
                out += [f"{path}: lacks {k!r}" + (f" of at most {most} characters" if most else "") for k, most in (("title", 80), ("what", 0)) if not text(part, k, most)]
                if part.get("who") not in WHO:
                    out.append(f"{path}: 'who' is claude or you")
                for key in ("files", "installs", "commands", "findings"):
                    if not isinstance(part.get(key, []), list) or not all(isinstance(x, str) and x.strip() for x in part.get(key, [])):
                        out.append(f"{path}: {key!r} is a list of texts")
                        part[key] = []
                # A finished part of an older plan has no guide, and needs none any more.
                if data["steps"].get(name, {}).get("state") not in ("done", "skipped"):
                    if part.get("who") == "you":
                        out += [f"{path}: {fault}" for fault in unclear(part.get("guide"), part)]
                    if new or data.get("first"):
                        out += [f"{path}: {fault}" for fault in self.data_faults(part)]
                app = part.get("app") or {}
                if not isinstance(app, dict) or not all(isinstance(why, str) and why.strip() for why in app.values()):
                    out.append(f"{path}: 'app' gives, for each file of the software, why it still does the same")
                    app = {}
                out += [f"{path}: 'app' names {f}, which is not in 'files'" for f in app if f not in part.get("files", [])]
                if named := [f for f in self.guide.known(data.get("base", ""), part.get("files", [])) if of_app(f) and f not in app]:
                    fixes.append(f"  {path}: {', '.join(named)}")
                if part.get("installs"):
                    if name != "setup":
                        out.append(f"{path}: put every install in the setup step, so that the person approves them together")
                    if not text(part, "undo"):
                        out.append(f"{path}: say in 'undo' how to remove what it installs")
                    out += [f"{path}: name the exact version of {x!r}" for x in part["installs"] if not re.search(r"\d+\.\d+|sha256:", x)]
                out += [f"{path}: there is no problem {f!r} in the scope" for f in part.get("findings", []) if f not in data["scope"]]
                solved |= set(part.get("findings", []))
                if part.get("feature"):
                    served.add(part["feature"])
                    if part["feature"] not in calls:
                        out.append(f"{path}: there is no AI call {part['feature']!r}")
                checks, marks = part.get("checks") or [], set()
                if not 1 <= len(checks) <= 6:
                    out.append(f"{path}: needs 1 to 6 checks")
                for check in checks:
                    where = f"{path}/{check.get('id')}"
                    if not ID.fullmatch(check.get("id") or "") or check["id"] in marks:
                        out.append(f"{where}: each check needs its own id")
                    marks.add(check.get("id"))
                    if not text(check, "label", 110):
                        out.append(f"{where}: lacks a 'label' of at most 110 characters")
                    if check.get("by") not in BY:
                        out.append(f"{where}: 'by' is one of {', '.join(BY)}")
                    elif check["by"] == "command" and part.get("who") == "you":
                        out.append(f"{where}: Claude cannot run a check in a substep that is the person's")
                    elif check["by"] == "data":
                        needs = check.get("needs")
                        if needs not in COUNTS:
                            out.append(f"{where}: 'needs' is one of {', '.join(COUNTS)}")
                        elif COUNTS[needs] and not (isinstance(check.get("at_least"), int) and check["at_least"] > 0):
                            out.append(f"{where}: needs the number 'at_least'")
                        if needs == "rows":
                            if (part.get("guide") or {}).get("task") != "list":
                                out.append(f"{where}: 'rows' counts the rows of a list, so the part is the person's and its guide has the task 'list'")
                        elif not part.get("feature"):
                            out.append(f"{where}: the substep needs the 'feature' whose data is counted")
        if fixes:
            out.append("this plan does not change what the software does, and these files are part of it. If a change only records the AI call, say so under 'app'. "
                       "Otherwise take it out: a fix belongs in the improvement report\n" + "\n".join(fixes) + "\n")
        left = plan.get("left_out") or {}
        for key in data["scope"]:
            if (key in solved) == bool(str(left.get(key) or "").strip()):
                out.append(f"problem {key!r} belongs in one substep's 'findings', or in 'left_out' with the reason")
        out += [f"no substep has the feature {c!r}, which the person chose" for c in data["calls"] if c not in served and not left.get(c)]
        out += [f"'left_out' names {k!r}, which is not in the scope" for k in left if k not in data["scope"] + data["calls"] and k in findings]
        if redact(str(plan))[1]:
            out.append("the plan contains something that looks like a secret; name the setting, not its value")
        return out

    @staticmethod
    def data_faults(part: dict) -> list[str]:
        """In the first run an LLM generates the data, and it is said wherever that happens."""
        out, made = [], part.get("llm_data")
        text = lambda k, most: isinstance(made.get(k), str) and 0 < len(made[k].strip()) <= most  # noqa: E731
        if part.get("who") == "you" and isinstance(part.get("guide"), dict) and part["guide"].get("task") in DATA:
            out.append("nobody labels or checks data during the first run. Give this part to Claude with 'llm_data'; people check it afterwards, with the annotate skill")
        if made is None:
            if part.get("who") == "claude" and any(c.get("needs") in MADE for c in part.get("checks") or [] if isinstance(c, dict)):
                out.append("this part makes data, so it needs 'llm_data' with what is generated, what a good answer is, and who checks it later")
            return out
        if not isinstance(made, dict) or part.get("who") != "claude":
            return [*out, "'llm_data' belongs to a part of Claude, and has 'what' and 'expert', and 'good' for an AI call"]
        out += [f"'llm_data' lacks {k!r} of at most {most} characters: {what}" for k, most, what in (
            ("what", 200, "what the LLM generates, and how much"), ("expert", 60, "who knows the subject and checks it later"),
            *([("good", 1200, "what a good answer is")] if part.get("feature") else [])) if not text(k, most)]
        return out

    def show(self) -> None:
        data = self.need("planning", "work")
        again = [k for k, s in data["steps"].items() if s["state"] == "replanning"]
        if data["phase"] == "work" and not again:
            raise Bad("nobody asked for a change of the plan")
        plan = read(self.guide.audit / "implement/plan.json")
        if not plan:
            raise Bad(".repo-audit/implement/plan.json is missing")
        errors = self.errors(plan, data)
        if data["phase"] == "work":
            old, new = {s["id"]: s for s in data["plan"]["steps"]}, {s.get("id"): s for s in plan.get("steps") or []}
            fixed = [k for k, s in data["steps"].items() if s["state"] in ("done", "skipped")]
            errors += [f"{k}: this step is finished and cannot change" for k in fixed if new.get(k) != old[k]]
            if [k for k in new if k in fixed] != fixed:
                errors.append("the finished steps stay in the same order")
        if errors:
            raise Bad("the plan cannot be shown yet:\n" + "\n".join(errors))
        diagram = self.drawn(plan, data)
        if data["phase"] == "planning":
            return self.save(data | {"plan": plan, "diagram": diagram, "draw": 0, "phase": "approve", "app_checked": True, "first": True, "since": time.time(), "note": ""})
        steps = {s["id"]: data["steps"][s["id"]] if s["id"] in fixed else {"state": "todo", "note": ""} for s in plan["steps"]}
        data |= {"plan": plan, "diagram": diagram, "steps": steps, "helper": None, "parts": {k: v for k, v in data["parts"].items() if k.split("/")[0] in fixed}}
        self.sort_findings(data)
        self.onward(data)
        self.advance(data)
        self.save(data)

    def drawn(self, plan: dict, data: dict) -> dict | None:
        """The diagrams of a plan, from diagram.json. A plan that is under way without any can stay so."""
        diagram = read(self.guide.audit / "implement/diagram.json") or data.get("diagram")
        if diagram is None and data["phase"] != "planning":
            return None
        if errors := faults(diagram, plan, (read(self.guide.file("map")) or {}).get("systems", [])):
            raise Bad("the plan is right, but its diagrams in .repo-audit/implement/diagram.json are not yet:\n" + "\n".join(errors))
        return {"pieces": diagram["pieces"], "links": diagram["links"]}

    def show_diagram(self) -> None:
        """Diagrams for a plan that is shown already."""
        data = self.need("approve", "work", "done")
        if not (self.guide.audit / "implement/diagram.json").is_file():
            raise Bad(".repo-audit/implement/diagram.json is missing")
        self.save(data | {"diagram": self.drawn(data["plan"], data), "draw": 0})

    def sort_findings(self, data: dict) -> None:
        """Problems in the plan are solved there, and not at the same time one by one."""
        items = self.guide.items()
        left = data["plan"].get("left_out") or {}
        for key in data["scope"]:
            if key in items and items[key]["state"] in ("open", "later", "planned"):
                items[key] |= {"state": "later", "note": left[key]} if left.get(key) else {"state": "planned", "note": ""}  # shown by a test, if it is about the app
        write(self.guide.file("items"), items)
        for key, step in data["steps"].items():
            if step["state"] == "skipped":
                self.settle(data, key)

    # ---- where the work stands --------------------------------------------------------

    def parts(self, data: dict, step: str) -> list:
        return next((s["substeps"] for s in data["plan"]["steps"] if s["id"] == step), [])

    def find(self, data: dict, path: str) -> tuple[str, dict]:
        """The step and the substep behind `step/substep`."""
        step, _, name = (path or "").partition("/")
        part = next((p for p in self.parts(data, step) if p["id"] == name), None) if data.get("plan") else None
        if not part:
            raise Bad(f"there is no substep {path!r}")
        return step, part

    def check(self, data: dict, path: str, part: dict, check: dict) -> dict:
        """One check with its colour: open, ok, failed or waived."""
        own = data["parts"].get(path, {})
        tick, runs = own.get("ticks", {}).get(check["id"], {}), own.get("runs", {}).get(check["id"], [])
        state, value = "open", ""
        if check["by"] == "command" and runs:
            wrong = [r for r in runs if r["should_fail"]][-1:]
            right = [r for r in runs if not r["should_fail"]][-1:]
            # A test that also passes on the broken code proves nothing.
            state = "failed" if any(not r["code"] for r in wrong) or any(r["code"] for r in right) else "ok" if right else "open"
        elif check["by"] == "you" and tick.get("ok"):
            state = "ok"
        elif check["by"] == "data":
            if check["needs"] == "rows":
                good, value = sheet.measure() if own.get("list") and (sheet := Sheet(self.guide.repo, own["list"])).path.is_file() else (False, "not ready yet")
            else:
                good, value = measure(Feature(self.guide.repo, part["feature"]), check["needs"], check.get("at_least", 0))
            state = "ok" if good else "open"
        if state != "ok" and tick.get("waived"):
            state, value = "waived", tick["waived"]
        return check | {"state": state, "value": value, "runs": runs}

    def checks(self, data: dict, step: str, part: dict) -> list:
        path = f"{step}/{part['id']}"
        kept = data["steps"].get(step, {}).get("final", {}).get(part["id"])  # recorded answers expire; a finished step stays finished
        return kept or [self.check(data, path, part, c) for c in part["checks"]]

    def ready(self, data: dict, step: str, part: dict) -> bool:
        if part["who"] == "you":
            return all(c["state"] in GREEN for c in self.checks(data, step, part))
        return data["parts"].get(f"{step}/{part['id']}", {}).get("state") == "built"

    def to_make(self, part: dict, own: dict) -> str:
        """What Claude still does before the person can do their part: get it ready, or correct a list they checked."""
        if part["who"] != "you":
            return ""
        if own.get("list"):
            sheet = Sheet(self.guide.repo, own["list"])
            return "prepare" if not sheet.path.is_file() else "correct-list" if sheet.data["state"] == "correcting" else ""
        guide = own.get("guide") or part.get("guide")
        # A list and something to look at exist only once the parts before them are built. An older plan has no guide at all.
        return "prepare" if not own.get("prepared") and (not guide or guide["task"] in ("list", "look")) else ""

    def experts(self) -> dict:
        """Who should check the data of an AI call or a list again, as the plan says."""
        data, out = self.data or {}, {}
        for step in (data.get("plan") or {}).get("steps", []):
            for part in step["substeps"]:
                own = data["parts"].get(f"{step['id']}/{part['id']}", {})
                if who := (own.get("guide") or part.get("guide") or part.get("llm_data") or {}).get("expert"):
                    out |= {key: who for key in (part.get("feature"), own.get("list")) if key}
        return out

    def state(self, data: dict, step: str) -> str:
        """The stored state, with the two that follow from the substeps: review and stuck."""
        own = data["steps"][step]
        if own.get("question") or own["state"] == "doing" and any(data["parts"].get(f"{step}/{p['id']}", {}).get("question") for p in self.parts(data, step)):
            return "stuck"
        if own["state"] == "doing" and all(self.ready(data, step, p) for p in self.parts(data, step)):
            return "review"
        return own["state"]

    def onward(self, data: dict) -> None:
        """Offer the next step once nothing else is open."""
        states = data["steps"]
        if any(s["state"] not in ("todo", "done", "skipped") for s in states.values()):
            return
        following = next((k for k, s in states.items() if s["state"] == "todo"), None)
        if following:
            states[following] |= {"state": "ready", "since": time.time()}
        data["phase"] = "work" if following else "done"

    def advance(self, data: dict) -> None:
        """The person approved the whole run: keep a step once every check is green, and start the next one. Anything else waits for them."""
        while data.get("auto") and data["phase"] == "work":
            key = next((k for k, s in data["steps"].items() if s["state"] == "ready" or self.state(data, k) == "review"), None)
            if key is None:
                return
            step = data["steps"][key]
            if step["state"] == "ready":
                step |= {"state": "doing", "since": time.time()}
                return
            if any(c["state"] not in GREEN for p in self.parts(data, key) for c in self.checks(data, key, p)):
                return
            self.keep(data, key)

    def keep(self, data: dict, key: str) -> None:
        data["steps"][key] |= {"final": self.freeze(data, key), "state": "done", "note": "", "since": time.time()}
        self.settle(data, key)
        self.onward(data)

    def view(self) -> dict | None:
        data = self.data
        if data is None:
            return None
        out = {k: data[k] for k in ("phase", "since", "scope", "calls", "note", "skipped", "answers")} | {"closing": data.get("closing", ""), "app_checked": bool(data.get("app_checked")),
               "diagram": data.get("diagram"), "draw": bool(data.get("draw")), "auto": bool(data.get("auto")), "first": bool(data.get("first")), "whole": bool(data.get("whole"))}
        out |= {"questions": self.questions(data), "asked": data["questions"] is not None, "names": self.calls(), "steps": [], "left_out": {}, "summary": "", "viewer": "", "project": ""}
        if data["plan"]:
            out |= {"summary": data["plan"]["summary"], "left_out": data["plan"].get("left_out") or {}, "viewer": data["plan"].get("viewer") or "", "project": data["plan"].get("project") or data.get("project") or ""}
            for number, step in enumerate(data["plan"]["steps"], 1):
                own = data["steps"].get(step["id"], {"state": "todo", "note": ""})
                parts = [part | {"path": f"{step['id']}/{part['id']}"} | {k: v for k, v in data["parts"].get(f"{step['id']}/{part['id']}", {}).items() if k not in ("runs", "ticks")}
                         | {"checks": self.checks(data, step["id"], part), "ready": self.ready(data, step["id"], part),
                            "making": "" if self.ready(data, step["id"], part) else self.to_make(part, data["parts"].get(f"{step['id']}/{part['id']}", {}))} for part in step["substeps"]]
                out["steps"].append(step | {"number": number, "substeps": parts, "note": own.get("note", ""), "question": own.get("question", ""), "since": own.get("since", 0),
                                            "state": self.state(data, step["id"]) if data["steps"] else "draft"})
        return out

    def index(self, data: dict) -> str:
        """The plan as a page of Markdown with a box for every check."""
        box = {"ok": "[x]", "waived": "[-]", "failed": "[ ] (failed)", "open": "[ ]"}
        names = {q["id"]: q["question"] for q in self.questions(data)}
        out = ["# Implementation plan", "", data["plan"]["summary"], "",
               "This plan does not change what the software does. What to improve there is in `improve.md`, next to this file." if data.get("app_checked") else OLD_DRAFT, ""]
        if data["phase"] == "approve":
            out += ["**A draft: not approved yet.**", ""]
        if data["answers"]:
            out += ["## Your decisions", ""] + [f"- {names.get(k, k)} **{a['option'] or a['note']}**" + (f" ({a['note']})" if a["option"] and a["note"] else "") for k, a in data["answers"].items()] + [""]
        for number, step in enumerate(data["plan"]["steps"], 1):
            state = self.state(data, step["id"]) if data["steps"] else "draft"
            out += [f"## {number}. {step['title']}" + ("" if state in ("draft", "todo") else f" ({state})"), "", step["goal"], ""]
            for place, part in enumerate(step["substeps"], 1):
                change = data["parts"].get(f"{step['id']}/{part['id']}", {}).get("change")
                guide = data["parts"].get(f"{step['id']}/{part['id']}", {}).get("guide") or part.get("guide") or {}
                yours = f" (you{': data to check' if guide.get('task') in DATA else ''})" if part["who"] == "you" else " (LLM-generated data)" if part.get("llm_data") else ""
                out += [f"- **{number}.{place} {part['title']}**" + yours + (f", commit {change['commit'][:10]}" if change else "")]
                if part["who"] == "you" and guide:
                    out.append(f"  - why: {guide['why']}")
                if part.get("llm_data"):
                    out.append(f"  - an LLM generates: {part['llm_data']['what']}. To check later by {part['llm_data']['expert']}")
                out += [f"  - touches `{f}` of the software: {why}" for f, why in (part.get("app") or {}).items()]
                if later := data["parts"].get(f"{step['id']}/{part['id']}", {}).get("later"):
                    out.append(f"  - for later work: {later}")
                out += [f"  - {box[c['state']]} {c['label']}" + (f": {c['value']}" if c["value"] else "") for c in self.checks(data, step["id"], part)]
            out.append("")
        if waits := self.guide.pending():
            out += ["## Data that people still have to check", "", "Good enough to build and try everything, but its scores say little about quality yet. Check it with `/repo-evals-auditor:annotate`, "
                    "and add what real users ask with `/repo-evals-auditor:collect`.", ""]
            out += [f"- [ ] {w['name']}: {w['llm']} of {w['total']} LLM-generated, {w['claude']} judged only by an LLM, {w['done']} checked by {w['expert'] or 'a specialist'}" for w in waits] + [""]
        if left := data["plan"].get("left_out"):
            titles = {k: f["title"] for k, f in self.findings().items()} | self.calls()
            out += ["## Left out", ""] + [f"- {titles.get(k, k)}: {why}" for k, why in left.items()] + [""]
        return "\n".join(out)

    def refresh(self) -> None:
        """Bring plan.md up to date, also after a verdict, which does not change the plan itself."""
        if (data := self.data) and data.get("plan"):
            (self.guide.audit / "plan.md").write_text(self.index(data), encoding="utf-8")

    # ---- Claude's side ----------------------------------------------------------------

    def scope(self, data: dict) -> dict:
        """The gaps to close, apart from the problems of the software that a test only shows."""
        findings = self.findings()
        return {"scope": [k for k in data["scope"] if not for_app(findings.get(k, {}))],
                "show with a test, do not fix": [k for k in data["scope"] if for_app(findings.get(k, {}))], "calls": data["calls"]}

    def job(self, ahead: bool = True) -> tuple[float, dict] | None:
        """What Claude does next for the plan, with the time it was asked."""
        data = self.data
        if data is None:
            return None
        if data["phase"] == "audit" and not ahead:
            return None
        if data["phase"] in ("audit", "asking") and data["questions"] is None:
            return data["since"], {"do": "questions", "always": ALWAYS} | {k: v for k, v in (*self.scope(data).items(), ("note", data["note"])) if v}
        said = {**self.scope(data), "answers": {q["id"]: {"question": q["question"]} | data["answers"].get(q["id"], {}) for q in self.questions(data)}}
        if data["phase"] == "planning":
            return data["since"], {"do": "write-plan", **said, "note": data["note"]}
        if data.get("draw"):
            return data["draw"], {"do": "draw", "how": "Write .repo-audit/implement/diagram.json for the plan that 'implement.py show' prints, as under 'The diagrams' in "
                                  "references/planning.md of the implement skill, and show it with 'implement.py diagram'."}
        if data["phase"] == "done" and not data.get("closing"):
            return time.time(), {"do": "close"} | ({"data that people still have to check, say this in the summary": waits} if (waits := self.guide.pending()) else {})
        if data["phase"] != "work":
            return None
        for key, step in data["steps"].items():
            if step.get("question") or step["state"] not in ("replanning", "undoing", "doing"):
                continue
            base = {k: v for k, v in (("note", step.get("note")), ("you asked", step.get("asked"))) if v}
            if step["state"] == "replanning":
                return step["since"], {"do": "change-step", "step": key, "answers": said["answers"], **base}
            if step["state"] == "undoing":
                own = [(p, data["parts"].get(f"{key}/{p['id']}", {})) for p in self.parts(data, key)]
                return step["since"], {"do": "undo-step", "step": key, **base, "commits": [c for _, o in reversed(own) for c in reversed(o.get("commits", []))],
                                       "undo": [p["undo"] for p, _ in reversed(own) if p.get("undo")]}
            for part in self.parts(data, key):
                if self.ready(data, key, part):
                    continue
                own = data["parts"].get(f"{key}/{part['id']}", {})
                make = self.to_make(part, own) if part["who"] == "you" else "build"
                if not make or own.get("question"):
                    break  # the person's turn
                more = {"list": own["list"], "file": (sheet := Sheet(self.guide.repo, own["list"])).data["file"], "wrong rows": sheet.wrong()} if make == "correct-list" else {}
                return own.get("since") or step["since"], {"do": make, **more, "substep": f"{key}/{part['id']}"} | {
                    k: v for k, v in part.items() if k != "id"} | {
                    k: v for k, v in (("note for the step", step.get("note")), ("note", own.get("note")), ("you asked", own.get("asked")), ("commits", own.get("commits"))) if v}
        return None

    # Each substep is built with a clean context: `next` names the work, and a new helper reads all of it with `job`.

    def hand_out(self, job: dict) -> dict:
        """The work of a step in a few words. The conversation that waits for the person does not need the rest."""
        if job["do"] not in HELPED:
            return job
        path, careful = job.get("substep") or job["step"], ""
        with self.guide.locked():
            data = self.data
            helper = self.helper(data, path)
            if helper["times"] >= 2:
                careful = "This job was given out twice before and never finished. Start no other helper: tell the person what the last one reported, and ask with 'stuck'."
            elif time.time() - helper["at"] < AT_WORK:
                careful = f"A helper was busy with this job {(time.time() - helper['at']) / 60:.0f} minutes ago. If it may still be at work, wait for it: two at once would undo each other's changes."
            data = data | {"row": 0, "helper": helper | {"times": helper["times"] + 1}}
            self.save(data)
        step, part = self.find(data, job["substep"]) if "substep" in job else (job["step"], None)
        title = part["title"] if part else next(s["title"] for s in data["plan"]["steps"] if s["id"] == step)
        return {"do": job["do"], "substep" if part else "step": job.get("substep", step), "title": title,
                "how": "Do not do this here. Start a new step-builder agent, which reads the whole job with 'implement.py job'. "
                       "If this session has no such agent, run 'implement.py job' with the repository and do the work yourself."} | ({"careful": careful} if careful else {})

    @staticmethod
    def helper(data: dict, path: str) -> dict:
        """How often this job was given out, and when its helper last gave a sign. Finished work clears it."""
        known = data.get("helper") or {}
        return known if known.get("path") == path else {"path": path, "at": 0, "times": 0}

    def take(self, job: dict) -> dict:
        """A helper reads its job: remember that somebody is at work on it."""
        if job["do"] in HELPED:
            with self.guide.locked():
                data = self.data
                self.save(data | {"helper": self.helper(data, job.get("substep") or job["step"]) | {"at": time.time()}})
        return self.whole(job)

    def whole(self, job: dict) -> dict:
        """Everything a helper with an empty context has to know about its job."""
        data = self.data
        if job["do"] not in HELPED:
            return job
        path = job.get("substep") or job["step"]
        step = next(s for s in data["plan"]["steps"] if s["id"] == path.split("/")[0])
        names = {q["id"]: q["question"] for q in self.questions(data)}
        before = [{"substep": key, "result": own["summary"]} | {k: v for k, v in (("for later", own.get("later")), ("commit", (own.get("change") or {}).get("commit", "")[:10])) if v}
                  for s in data["plan"]["steps"] for p in s["substeps"] if (own := data["parts"].get(key := f"{s['id']}/{p['id']}", {})).get("state") == "built"]
        out = {k: v for k, v in job.items() if k != "answers"} | {
            "goal of the step": step["goal"], "goal of the plan": data["plan"]["summary"], "branch now": self.guide.git("branch", "--show-current").strip(),
            "decisions": {names.get(k, k): ". ".join(t for t in (a.get("option"), a.get("note")) if t) for k, a in data["answers"].items()}, "done before": before}
        if "substep" in job:
            part = self.find(data, path)[1]
            out["checks"] = [{k: c[k] for k in ("id", "label", "by", "state")} for c in self.checks(data, step["id"], part)]
        return out

    def goes_on(self, path: str) -> str:
        """The next substep, if the helper that built this one can do it as well: both are small, and in the same step."""
        def small(part: dict) -> bool:
            return not part.get("installs") and not part.get("app") and len(part.get("files", [])) <= 3 and len(part["checks"]) <= 2
        data, job = self.data, self.guide.job() or {}
        after = job.get("substep", "")
        if after.split("/")[0] != path.split("/")[0] or data.get("row", 0) >= IN_A_ROW:
            return ""
        return after if small(self.find(data, path)[1]) and small(self.find(data, after)[1]) else ""

    def building(self, path: str, theirs: bool = False) -> tuple[dict, str, dict]:
        """The substep that Claude works on. `theirs` allows a part of the person that Claude is getting ready."""
        data = self.need("work")
        step, part = self.find(data, path)
        if data["steps"][step]["state"] != "doing":
            raise Bad(f"step {step!r} is {data['steps'][step]['state']!r}; the person has to start it first")
        if (part["who"] != "claude") != theirs:
            raise Bad(f"{path} is built by Claude, so close it with 'built'" if theirs else f"{path} is the person's own substep")
        return data, step, part

    def ran(self, path: str, run: dict) -> str:
        """Record the real result of a check, and give back its colour."""
        path, _, name = path.rpartition("/")
        data, _, part = self.building(path)
        check = next((c for c in part["checks"] if c["id"] == name and c["by"] == "command"), None)
        if not check:
            raise Bad(f"{path} has no command check {name!r}")
        own = data["parts"].setdefault(path, {"since": time.time()})
        own["state"] = "doing"
        runs = own.setdefault("runs", {}).setdefault(name, [])
        runs.append(run)
        del runs[:-6]
        data["helper"] = self.helper(data, path) | {"at": time.time()}
        self.save(data)
        return self.check(data, path, part, check)["state"]

    def built(self, path: str, summary: str, change: dict | None, later: str = "") -> None:
        data, step, part = self.building(path)
        if len(later) > LATER:
            raise Bad(f"--later has {len(later)} characters, and at most {LATER} are kept; leave out what the code or the plan already says")
        if not summary:
            raise Bad("say in --summary what was done, in plain words")
        bad = [c["id"] for c in self.checks(data, step, part) if c["by"] == "command" and c["state"] not in GREEN]
        if bad:
            raise Bad(f"these checks have not passed yet: {', '.join(bad)}. Run them, or ask with stuck")
        own = data["parts"].setdefault(path, {})
        if change:
            self.keep_change(data, part, own, change)
        elif part.get("files") and not own.get("change"):
            raise Bad("the plan names files for this substep; give the --commit, or --no-change if none was needed")
        if part.get("llm_data"):  # generated data that nobody can find is not labelled, and nobody will check it
            if part.get("feature") and not Feature(self.guide.repo, part["feature"]).examples():
                raise Bad("this part generates examples, and there are none yet. Record them with 'guide.py generate'")
            if short := [f"{c['label']}: {c['value'] or 'not yet'}" for c in self.checks(data, step, part) if c.get("needs") in MADE and c["state"] not in GREEN]:
                raise Bad("the generated data is not good enough yet: " + "; ".join(short) + ". Add more with 'guide.py generate', or write them again with --replace. It prints what to correct")
            if not part.get("feature") and not own.get("list"):
                raise Bad("this part generates data for people to check later. Record its rows with 'listed'")
        own |= {"state": "built", "summary": summary, "later": later, "since": time.time(), "note": "", "question": "", "asked": ""}
        data |= {"row": data.get("row", 0) + 1, "helper": None}
        self.advance(data)
        self.save(data)

    def generating(self, feature: str) -> dict | None:
        """The part of an approved step that is being built now and generates examples of this AI call."""
        data = self.data or {}
        for key, step in (data.get("steps") or {}).items():
            if data["phase"] == "work" and step["state"] == "doing":
                part = next((p for p in self.parts(data, key) if not self.ready(data, key, p)), {})
                if part.get("feature") == feature and part.get("llm_data"):
                    return part
        return None

    def listed(self, path: str, got: dict) -> None:
        """Rows that an LLM wrote while building, such as the expected results of a test. People check them afterwards."""
        data, _, part = self.building(path)
        if not part.get("llm_data") or part.get("feature"):
            raise Bad(f"{path} has no 'llm_data' for a list in the plan")
        own, sheet = data["parts"].setdefault(path, {"state": "doing", "since": time.time()}), Sheet(self.guide.repo, got.get("id"))
        errors = sheet.faults(got)
        if sheet.path.is_file() and sheet.data["part"] != path:
            errors.append(f"there is already another list {sheet.id!r}")
        if errors:
            raise Bad("this list cannot be recorded yet:\n" + "\n".join(errors))
        sheet.show(got, path)
        own["list"] = sheet.id
        self.save(data)

    def holds(self, sheet: Sheet) -> bool:
        """Whether a step that is under way corrects this list. Otherwise the annotate skill does."""
        data, (step, _, name) = self.data or {}, sheet.data["part"].partition("/")
        part = next((p for p in self.parts(data, step) if p["id"] == name), {}) if data.get("plan") else {}
        return data.get("phase") == "work" and data["steps"].get(step, {}).get("state") == "doing" and part.get("who") == "you"

    def keep_change(self, data: dict, part: dict, own: dict, change: dict, files: tuple = ()) -> None:
        """Add a commit to a substep, if it stays within what the person approved."""
        touched = change.pop("touched")
        # The person approved the files under 'app' with the step, or allowed another one in an answer.
        allowed = [*(part.get("app") or {}), *(f for f in touched if Path(f).name in own.get("asked", ""))]
        if data.get("base") and (extra := [f for f in self.guide.known(data["base"], touched) if of_app(f) and f not in allowed]):
            raise Bad(f"this commit changes the software itself: {', '.join(extra)}. The plan does not allow that. Take that part out, and add the idea with 'found'. "
                      "If the recording cannot work without it, ask with 'stuck' and name the file")
        change["unplanned"] = [f for f in touched if f not in (*part.get("files", []), *files)]
        if change["commit"] in own.get("commits", []):
            raise Bad("this commit was already shown; give the new one, or --no-change")
        if before := own.get("change"):  # a correction comes on top, and the person sees both
            whole = before["diff"].rstrip("\n") + "\n" + change["diff"]
            change |= {"diff": whole[:80_000], "cut": before["cut"] or change["cut"] or len(whole) > 80_000,
                       "unplanned": list(dict.fromkeys(before["unplanned"] + change["unplanned"]))}
        own["commits"] = own.get("commits", []) + [change["commit"]]
        own["change"] = change

    def prepared(self, path: str, got: dict, change: dict | None) -> None:
        """A part of the person is ready for them: how to do it, and the list to check if it is about one."""
        data, _, part = self.building(path, theirs=True)
        own = data["parts"].setdefault(path, {"state": "todo"})
        guide = got.get("guide") or own.get("guide") or part.get("guide")
        errors, listed = unclear(guide, part), got.get("list")
        if not errors and guide["task"] == "list":
            if not isinstance(listed, dict):
                errors.append("the person is asked to check a list, so prepared.json needs the 'list' with its rows")
            elif own.get("list") and listed.get("id") != own["list"]:
                errors.append(f"a corrected list keeps its id, {own['list']!r}")
            else:
                sheet = Sheet(self.guide.repo, listed.get("id"))
                errors += sheet.faults(listed)
                if sheet.path.is_file() and sheet.data["part"] != path:
                    errors.append(f"there is already another list {sheet.id!r}")
        if errors:
            raise Bad("this part is not ready for the person yet:\n" + "\n".join(errors))
        if change:
            self.keep_change(data, part, own, change, (listed["file"],) if guide["task"] == "list" else ())
        if guide["task"] == "list":
            sheet.show(listed, path)
            own["list"] = sheet.id
        if got.get("project"):
            data["project"] = str(got["project"])[:100]
        own |= {"guide": guide, "prepared": True, "since": time.time(), "note": "", "question": "", "asked": ""}
        self.save(data | {"helper": None})

    def stuck(self, path: str, question: str) -> None:
        data = self.need("work")
        if "/" in path:
            _, part = self.find(data, path)
            if part["who"] == "you" and not self.to_make(part, data["parts"].get(path, {})):
                raise Bad(f"{path} is ready, and it is the person's turn")
            data, _, _ = self.building(path, theirs=part["who"] == "you")
            own = data["parts"].setdefault(path, {"state": "doing", "since": time.time()})
        elif data["steps"].get(path, {}).get("state") in ("replanning", "undoing"):
            own = data["steps"][path]
        else:
            raise Bad("give --substep step/substep, or --step for a step you are changing or undoing")
        own |= {"question": question, "note": "", "asked": ""}
        self.save(data | {"helper": None})

    def close(self, text: str) -> None:
        self.save(self.need("done") | {"closing": text})

    def undone(self, step: str) -> None:
        data = self.need("work")
        if data["steps"].get(step, {}).get("state") != "undoing":
            raise Bad(f"nobody asked to undo {step!r}")
        for key, own in data["steps"].items():
            if own["state"] == "ready":
                own["state"] = "todo"
            if key == step:
                data["steps"][key] = {"state": "ready", "note": "", "since": time.time()}
        for key, own in data["parts"].items():
            if key.split("/")[0] == step and own.get("list") and (sheet := Sheet(self.guide.repo, own["list"])).path.is_file():
                sheet.update(aside=True)  # what was said about its rows counts again if the step is done again
        data["parts"] = {k: v for k, v in data["parts"].items() if k.split("/")[0] != step}
        self.save(data | {"helper": None})

    # ---- the person's side ----------------------------------------------------------------

    def choose_scope(self) -> None:
        """The person asked for the first run from audit to score, so the usual scope is chosen for them. They can change it until they approve."""
        data, items = self.need("audit"), self.guide.items()
        scope = [k for k, f in self.findings().items() if items[k]["state"] == "open" and f["severity"] != "low" and not f.get("found")]
        calls = list(self.calls())[:1]
        if scope or calls:
            self.save(data | {"scope": scope, "calls": calls, "phase": "asking", "since": time.time(), "note": "", "plan": None, "whole": True})

    def record(self, body: dict, note: str) -> None:
        act, data = body.get("plan"), self.need()
        phase = data["phase"]
        if act == "begin" and phase == "audit":
            items, calls = self.guide.items(), self.calls()
            scope, chosen = body.get("scope") or [], body.get("calls") or []
            if not scope and not chosen:
                raise Bad("choose at least one problem or one AI call")
            if wrong := [k for k in scope if items.get(k, {}).get("state") not in ("open", "later")] + [c for c in chosen if c not in calls]:
                raise Bad(f"these cannot be in the plan: {', '.join(map(str, wrong))}")
            data |= {"scope": scope, "calls": chosen, "phase": "asking", "since": time.time(), "note": note, "plan": None, "whole": False}
        elif act == "scope" and phase in ("asking", "approve"):
            data |= {"phase": "audit", "since": time.time()}
        elif act == "answers" and phase == "asking" and data["questions"] is not None:
            got = body.get("answers") or {}
            for q in self.questions(data):
                a = got.get(q["id"]) or data["answers"].get(q["id"]) or {}
                option, said = a.get("option") or "", str(a.get("note") or "").strip()[:2000]
                if option not in [o["label"] for o in q["options"]] and (option or not said):
                    raise Bad(f"this question has no answer yet: {q['question']}")
                data["answers"][q["id"]] = {"option": option, "note": said}
            data |= {"phase": data.pop("back", "planning"), "since": time.time()}
        elif act == "rethink" and phase == "approve":
            data |= {"phase": "asking", "since": time.time()}
        elif act == "revise" and phase == "approve" and note:
            data |= {"phase": "planning", "since": time.time(), "note": note}
        elif act == "approve" and phase == "approve":
            if not data.get("app_checked"):
                raise Bad(OLD_DRAFT + " Ask for changes first, so that it is written again.")
            data |= {"phase": "work", "steps": {s["id"]: {"state": "todo", "note": ""} for s in data["plan"]["steps"]}, "parts": {},
                     "base": self.guide.git("rev-parse", "HEAD").strip(), "auto": body.get("all") is True}
            self.sort_findings(data)
            self.onward(data)
        elif act in ("all", "pause") and phase == "work":
            data["auto"] = act == "all"  # a pause lets the step that is under way finish
        elif act == "draw" and phase in ("approve", "work", "done"):
            data["draw"] = time.time()
        elif phase in ("work", "done") and body.get("step") in data["steps"]:
            self.record_step(data, act, body, note)
        else:
            raise Bad("this is not possible now, or it needs a note")
        self.advance(data)
        self.save(data)

    def record_step(self, data: dict, act: str, body: dict, note: str) -> None:
        key = body["step"]
        step, state, now = data["steps"][key], self.state(data, key), time.time()
        if body.get("seen", state) != state:
            raise Bad("this step has moved on; look at it again")
        if act == "start" and state == "ready":
            step |= {"state": "doing", "since": now, "note": note}
        elif act == "change" and state == "ready" and note:
            step |= {"state": "replanning", "since": now, "note": note}
        elif act == "skip" and state == "ready" and note:
            step |= {"state": "skipped", "note": note, "final": self.freeze(data, key)}
            self.settle(data, key)
            self.onward(data)
        elif act == "reopen" and state == "skipped":
            if any(s["state"] not in ("todo", "ready", "done", "skipped") for s in data["steps"].values()):
                raise Bad("finish the step that is under way first")
            for other in data["steps"].values():
                other["state"] = "todo" if other["state"] == "ready" else other["state"]
            data["steps"][key] = {"state": "ready", "note": "", "since": now}
            data |= {"phase": "work", "closing": ""}
            self.settle(data, key)
        elif act == "reply" and state == "stuck" and note:
            own = step if step.get("question") else next(o for p in self.parts(data, key) if (o := data["parts"].get(f"{key}/{p['id']}", {})).get("question"))
            own |= {"asked": own["question"], "question": "", "note": note, "since": now}
        elif act in ("tick", "waive") and step["state"] == "doing":
            path, _, name = str(body.get("check") or "").rpartition("/")
            _, part = self.find(data, path)
            check = next((c for c in part["checks"] if c["id"] == name), None)
            if not check or path.split("/")[0] != key or act == "tick" and check["by"] != "you" or act == "waive" and not note:
                raise Bad("this check cannot be ticked, or skipping it needs a reason")
            own = data["parts"].setdefault(path, {"state": "todo", "since": now})
            own.setdefault("ticks", {})[name] = {"ok": body.get("ticked") is not False, "at": now} if act == "tick" else {"waived": note, "at": now}
        elif act == "redo" and state == "review" and note:
            path = f"{key}/{body.get('substep')}"
            _, part = self.find(data, path)
            if part["who"] != "claude":
                raise Bad("this substep is yours")
            own = data["parts"][path]
            # The results of the version that is being replaced no longer count.
            own |= {"state": "todo", "note": note, "since": now, "ticks": {}, "runs": {k: [r for r in v if r["should_fail"]] for k, v in own.get("runs", {}).items()}}
        elif act == "keep" and state == "review":
            still = [c["label"] for p in self.parts(data, key) for c in self.checks(data, key, p) if c["state"] not in GREEN]
            if still:
                raise Bad(f"these checks are not green yet: {'; '.join(still)}")
            self.keep(data, key)
        elif act == "undo" and state in ("review", "done"):
            later = list(data["steps"])[list(data["steps"]).index(key) + 1:]
            if any(data["steps"][k]["state"] not in ("todo", "ready", "skipped") for k in later):
                raise Bad("a later step builds on this one; undo that one first")
            step.pop("final", None)
            step |= {"state": "undoing", "note": note, "since": now}
            data |= {"phase": "work", "closing": "", "auto": False}  # an undone step does not start again by itself
            self.settle(data, key)
        else:
            raise Bad("this is not possible now, or it needs a note")

    def freeze(self, data: dict, step: str) -> dict:
        return {p["id"]: self.checks(data, step, p) for p in self.parts(data, step)}

    def settle(self, data: dict, step: str) -> None:
        """Carry the result of a step over to the map: gaps are closed, problems of the software are shown by a test."""
        items, state, findings = self.guide.items(), data["steps"][step], self.findings()
        places = {}
        for s in data["plan"]["steps"]:
            for p in s["substeps"]:
                for f in p.get("findings", []):
                    places.setdefault(f, []).append((s["id"], p["id"]))
        for key, where in places.items():
            if key not in items or step not in [s for s, _ in where] or items[key]["state"] not in ("planned", "solved", "shown", "later"):
                continue
            states = [data["steps"][s]["state"] for s, _ in where]
            change = next((c for s, p in reversed(where) if (c := data["parts"].get(f"{s}/{p}", {}).get("change"))), None)
            if all(s == "done" for s in states):
                runs = [r | {"label": c["label"]} for s, p in where for c in data["steps"][s]["final"][p] for r in c["runs"]]
                items[key] |= {"state": "shown" if for_app(findings[key]) else "solved", "note": "", "since": time.time(), "runs": runs, **({"change": change} if change else {})}
            elif "skipped" in states:
                items[key] |= {"state": "later", "note": state["note"]}
            else:
                items[key] |= {"state": "planned", "note": "", "change": None}
        write(self.guide.file("items"), items)
