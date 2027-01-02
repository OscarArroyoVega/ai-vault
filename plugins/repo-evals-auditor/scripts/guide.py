#!/usr/bin/env python3
"""The guided interface: a local page with what the audit found, and with the recorded answers of an AI feature.

The audit, which changes nothing:
    guide.py open <repo> [--no-browser]           open the site, print its address, and say what is on it: an audit,
                                                  one that is not finished, or none yet
    guide.py open <repo> --new [--no-browser] [--drop-plan]
                                                  begin a new audit there
    guide.py open <repo> --data [--new]           open it on the data, for the annotate and collect skills; without an
                                                  audit or a plan it is a smaller page about the AI calls
    guide.py say <repo> "<text>"                  show what is being worked on now
    guide.py ask <repo> map                       show the map, wait, and print the answer
    guide.py problems <repo>                      show the checked findings on the map and in the index

Tracing and evals that the person asked for on the page, in that order:
    guide.py next <repo>                          wait for the next job and print it as JSON
    guide.py plan <repo> --finding ID             show the plan in .repo-audit/plans/ID.json for approval
    guide.py run <repo> --finding ID --label "<text>" [--should-fail] -- <command>
                                                  run a check and record its real result
    guide.py change <repo> --finding ID --commit SHA --summary "<text>"
                                                  show a finished fix for review
    guide.py undone <repo> --finding ID           a fix was reverted as asked
    guide.py stuck <repo> "<question>" --finding ID   ask the person something before going on
    guide.py done <repo> "<text>"                 close the audit with a summary

Recorded answers of one AI feature, judged by the person and turned into an eval:
    guide.py observe <repo>                       show .repo-audit/observe.json: what each AI call records
    guide.py script <repo> "<what it reads>" --feature F --file PATH --says "<last line it prints>" -- <command>
                                                  show the export script, which only the person runs
    guide.py generate <repo> --feature F [--replace]
                                                  add the LLM-generated examples in .repo-audit/generated/F.jsonl, marked
                                                  as such; for an approved step, or if the person asked on the page.
                                                  --replace first drops the generated ones that no person checked
    guide.py listed <repo> --list L               show a corrected list again, from .repo-audit/suggested/L.json
    guide.py suggested <repo> --feature F         take Claude's verdicts from .repo-audit/suggested/F.jsonl
    guide.py drafted <repo> (--feature F | --list L)
                                                  take them as a first version, which a person checks later
    guide.py evaluate <repo> --feature F --label "<text>" [--recorded-only] [--folder evals/F] -- <command>
                                                  write the approved examples, check the grader, score the app
    guide.py examples <repo> --feature F          count the approved examples and say where the tuning ones are
    guide.py stuck <repo> "<what went wrong>" --feature F

    guide.py answer <repo> '<json>'               record what the person said in the chat
    guide.py close <repo>                         stop the page

`ask` and `next` exit with 3 if nothing came within --wait seconds; run them again to keep waiting.
The page listens on 127.0.0.1 only, needs the key in its address, and loads nothing from the internet.
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build_report import build, improvements
from cases import Bad, Feature, features, lines, rewrite
from check_findings import for_app
from find_llm_calls import redact
from phoenix import calls
from plan import Plan
from sheets import Sheet, sheets
from store import load, patient, read, utf8, write

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "ui/guide.html"
FILES = {f"/fonts/{font.name}": (font, "font/woff2") for font in (HERE.parent / "ui/fonts").glob("*.woff2")} | {
    "/plan.js": (HERE.parent / "ui/plan.js", "text/javascript"), "/data.js": (HERE.parent / "ui/data.js", "text/javascript"), "/diagram.js": (HERE.parent / "ui/diagram.js", "text/javascript"), "/plan.css": (HERE.parent / "ui/plan.css", "text/css")}
PAGE_VERSION = 7  # a page that is still open from an older version of the plugin is replaced
# What the audit found is only read. The person can say that something is not a problem, and take that back.
FOUND = {"open": {"no": "no"}, "later": {"no": "no"}, "no": {"back": "open"}}
# Work the person asked for: tracing, an eval, a grader. Where it can be, and what is possible there. The value is the next place.
ACTIONS = {
    "open": {"fix": "planning", "later": "later", "no": "no"},
    "later": {"fix": "planning", "no": "no"},
    "no": {"fix": "planning", "later": "later"},
    "approve": {"approve": "fixing", "revise": "planning", "later": "later"},
    "review": {"keep": "solved", "redo": "fixing", "undo": "undoing"},
    "solved": {"redo": "fixing", "undo": "undoing"},  # a fault can show up after the fix was kept
    "stuck": {"reply": None, "later": "later"},  # a reply goes back to where the question came from
    "planned": {}, "shown": {},  # solved, or shown by a test, in a step of the implementation plan, see plan.py
}
FIELDS = {"input": "input", "output": "output", "model": "model", "version": "prompt version", "cost": "tokens and cost",
          "time": "time taken", "error": "errors", "request_id": "request ID"}
KINDS = ("code", "model", "mixed", "training", "evaluation")
JOBS = {"planning": "plan", "fixing": "fix", "undoing": "undo"}
NEEDS_NOTE = {"no", "revise", "redo", "reply"}
IDLE_LIMIT = 12 * 60 * 60
NO_ANSWER = 3


class Guide:
    def __init__(self, repo: Path):
        self.repo = repo.resolve()
        self.audit = self.repo / ".repo-audit"
        self.dir = self.audit / "guide"
        self.plan = Plan(self)

    def file(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    @contextlib.contextmanager
    def locked(self):
        """The page and Claude's commands are separate processes that change the same files."""
        self.dir.mkdir(parents=True, exist_ok=True)
        lock, end = self.dir / "lock", time.time() + 10
        while True:
            try:
                patient(lambda: lock.touch(exist_ok=False))  # Windows also refuses while the last one is being deleted
                break
            except FileExistsError:
                if time.time() > end:  # left behind by a process that was stopped
                    lock.unlink(missing_ok=True)
                time.sleep(0.02)
        try:
            yield
        finally:
            patient(lambda: lock.unlink(missing_ok=True))

    def state(self) -> dict:
        state = read(self.file("state"))
        if state is None:
            raise Bad("the guide was not opened here; run guide.py open first")
        return state

    def items(self) -> dict:
        return read(self.file("items"), {})

    def update(self, **changes) -> None:
        write(self.file("state"), self.state() | changes)

    # ---- opening -----------------------------------------------------------

    def prepare(self) -> None:
        """The folder of the audit, which git ignores."""
        self.audit.mkdir(exist_ok=True)
        (self.audit / ".gitignore").write_text("*\n")

    def idle(self) -> None:
        """The site without an audit. The person can ask for one there."""
        if read(self.file("state"), {}).get("phase") != "none":
            self.prepare()
            write(self.file("state"), {"phase": "none", "waiting": False, "ask": 0, "finish": False, "mode": "audit", "message": ""})

    def set_aside(self) -> None:
        """Keep the reports of the audit that a new one replaces."""
        if not self.file("problems").is_file():
            return
        folder = self.audit / "earlier" / time.strftime("%Y-%m-%d-%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("report.md", "improve.md", "plan.md"):
            if (self.audit / name).is_file():
                patient(os.replace, self.audit / name, folder / name)
        if (self.audit / "findings.json").is_file():
            shutil.copyfile(self.audit / "findings.json", folder / "findings.json")

    def reset(self, drop_plan: bool = False, evaluating: bool = False) -> None:
        """Begin a new audit; what the person rejected last time stays in rejected.json."""
        before = read(self.file("state"), {})
        asked = before.get("asked") or {}
        self.plan.archive(drop_plan or asked.get("drop", False))
        self.set_aside()
        titles = {f["id"]: f["title"] for f in read(self.file("problems"), {}).get("findings", [])}
        kept = {r["id"]: r for r in read(self.file("rejected"), [])}
        for key, item in self.items().items():
            kept.pop(key, None)
            if item["state"] == "no":
                kept[key] = {"id": key, "title": titles[key], "note": item["note"]}
        write(self.file("rejected"), list(kept.values()))
        for name in ("map", "problems", "items", "mapanswer", "observe"):
            self.file(name).unlink(missing_ok=True)
        write(self.file("state"), {"phase": "map", "waiting": False, "ask": 0, "finish": False, "mode": "audit",
                                   "message": "Reading the repository", "begun": time.time(), "full": before.get("full", False)})
        if not evaluating:  # an empty plan makes the page the site with the tabs Audit, Plan and Data
            self.plan.start()

    def report(self) -> None:
        """Bring report.md and improve.md up to date with the page."""
        if self.file("problems").is_file() and (self.audit / "map.json").is_file():
            build(self.audit)

    def git(self, *args) -> str:
        done = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True, errors="replace", encoding="utf-8")
        return done.stdout if not done.returncode else ""

    def known(self, commit: str, names: list) -> list[str]:
        """Which of these files the repository already had at that commit."""
        there = set(self.git("ls-tree", "-r", "-z", "--name-only", commit or "HEAD", "--", *names).split("\0")) if names else set()
        return [n for n in names if n in there]

    def address(self) -> str | None:
        """The address of a page that is already running here, or None."""
        server = read(self.file("server"))
        if not server:
            return None
        request = urllib.request.Request(f"http://127.0.0.1:{server['port']}/data", headers={"X-Key": server["key"]})
        try:
            # No proxy: this is always the local machine.
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=2) as reply:
                if json.loads(reply.read())["data"].get("page") != PAGE_VERSION:
                    return None
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            return None
        return f"http://127.0.0.1:{server['port']}/#{server['key']}"

    # ---- what the page shows -------------------------------------------------

    def bundle(self) -> dict:
        beat, findings, items, state = self.dir / "listening", read(self.file("problems"), {}).get("findings", []), self.items(), self.state()
        shown = self.file("problems").is_file()
        return {"page": PAGE_VERSION, "repo": self.repo.name, "folder": str(self.repo), "state": state, "map": read(self.file("map")),
                "findings": [f | {"app": for_app(f)} for f in findings], "items": items, "improve": improvements(self.audit, findings, items),
                "observe": read(self.file("observe")), "features": [f.view(self.role(state)) for f in features(self.repo)], "plan": self.plan.view(),
                "lists": [s.view() for s in sheets(self.repo)], "role": self.role(state), "pending": self.pending(),
                "listening": beat.is_file() and time.time() - beat.stat().st_mtime < 6, "seen": self.seen(),
                "report": load(self.audit / "report.md") if shown else "", "audited": self.audited() if shown else 0,
                "mapped": (read(self.file("mapanswer")) or {}).get("ok") is True}

    @staticmethod
    def role(state: dict) -> str:
        """Who sits at the page and checks data: a developer, or somebody who knows the subject."""
        return state.get("role", "developer")

    def pending(self) -> list[dict]:
        """Data that a specialist did not check yet, with how much of it an LLM wrote and judged."""
        experts, out = self.plan.experts(), []
        for tab, thing, name in [*(("review", f, f.info["name"]) for f in features(self.repo)), *(("list", s, s.data["title"]) for s in sheets(self.repo))]:
            levels = thing.levels()
            # A list from the first run has no verdict at all, and that is just what has to be seen.
            total = len(thing.data["rows"]) if tab == "list" and not self.plan.holds(thing) else sum(levels.values())
            if total > levels["specialist"]:
                out.append({"tab": tab, "id": thing.id, "name": name, "done": levels["specialist"], "total": total, "claude": levels["claude"],
                            "llm": thing.sources()["llm"] if tab == "review" else total, "expert": experts.get(thing.id, "")})
        return out

    def recorded(self) -> dict:
        """The recorded calls, read from Phoenix on this computer for the page. Claude never gets them."""
        plan = self.plan.view() or {}
        return calls(plan.get("viewer") or "", plan.get("project") or "")

    def audited(self) -> float:
        """When the audit on the page was made."""
        if at := self.state().get("audited"):
            return at
        with contextlib.suppress(OSError):
            return round((self.audit / "findings.json").stat().st_mtime)
        return 0

    def seen(self) -> float:
        """When something last changed here. While Claude works, each of its commands leaves such a sign."""
        times = [0.0]
        for file in self.dir.glob("*.json"):
            with contextlib.suppress(OSError):
                times.append(file.stat().st_mtime if file.name != "server.json" else 0)
        return round(max(times), 1)

    def context(self, evidence: dict) -> dict:
        """The quoted line with its neighbours, read from the file itself."""
        path = (self.repo / evidence["file"]).resolve()
        if not path.is_relative_to(self.repo) or not path.is_file():
            return evidence
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        first = max(evidence["line"] - 4, 0)
        return evidence | {"code": [redact(line[:300])[0] for line in lines[first:evidence["line"] + 3]], "first": first + 1}

    def map_errors(self, systems: list) -> list[str]:
        errors, ids = [], {s.get("id") for s in systems}
        for system in systems:
            name = system.get("id")
            errors += [f"{name}: lacks {k}" for k in ("id", "name", "purpose", "files") if not system.get(k)]
            if system.get("kind") not in KINDS:
                errors.append(f"{name}: kind must be one of {', '.join(KINDS)}")
            errors += [f"{name}: depends on {d!r}, which is not on the map" for d in system.get("depends_on") or [] if d not in ids]
            errors += [f"{name}: {f} does not exist" for f in system.get("files") or [] if not (self.repo / f).exists()]
            if entry := system.get("entry"):
                file, _, line = entry.rpartition(":")
                path = self.repo / (file or entry)
                if not path.is_file():
                    errors.append(f"{name}: entry {entry} is not a file and line")
                elif not line.isdigit() or not 1 <= int(line) <= len(path.read_bytes().splitlines()):
                    errors.append(f"{name}: entry {entry} is outside the file")
        return errors

    def show_map(self) -> None:
        data = read(self.audit / "map.json")
        if not data or not data.get("systems"):
            raise Bad(".repo-audit/map.json has no systems")
        if errors := self.map_errors(data["systems"]):
            raise Bad("the map does not match the repository:\n" + "\n".join(errors))
        write(self.file("map"), data)

    def show_problems(self) -> None:
        findings = self.audit / "findings.json"
        check = subprocess.run([sys.executable, HERE / "check_findings.py", findings, "--repo", self.repo],
                               capture_output=True, text=True, encoding="utf-8")
        if check.returncode:
            raise Bad(f"the findings do not pass the evidence check yet:\n{check.stdout}{check.stderr}")
        data = read(findings)
        data = data if isinstance(data, list) else data["findings"]
        order = {"high": 0, "medium": 1, "low": 2}
        ids = {f["id"] for f in data}
        # What was found after the audit stays when the audit's own findings are corrected and shown again.
        later = [f for f in read(self.file("problems"), {}).get("findings", []) if f.get("found") and f["id"] not in ids]
        data = sorted(data, key=lambda f: order[f["severity"]]) + later
        for number, finding in enumerate(data, 1):
            finding["number"] = number  # the same number as in report.md
            finding["evidence"] = [self.context(e) for e in finding["evidence"]]
        self.show_map()
        with self.locked():
            if any(i["state"] != "open" for i in self.items().values()):
                raise Bad("work on these problems has begun; open a new audit to replace them")
            write(self.file("problems"), {"findings": data})
            write(self.file("items"), {f["id"]: {"state": "open", "note": ""} for f in data})
            self.update(phase="problems", message="", audited=round(time.time()))
            if self.plan.data:  # not on the smaller page
                self.plan.start()
                if self.state().get("full"):  # the implement skill asked for everything, from the audit to the first score
                    self.update(full=False)
                    self.plan.choose_scope()
            self.report()

    def add_found(self, findings: list, where: str) -> None:
        """Add what was found after the audit, for the improvement report. It is not solved here."""
        data, items = read(self.file("problems"), {"findings": []}), self.items()
        number = max((f["number"] for f in data["findings"]), default=0)
        for finding in findings:
            if finding["id"] in items:
                raise Bad(f"there is already a problem {finding['id']!r}")
            number += 1
            data["findings"].append(finding | {"number": number, "found": where, "evidence": [self.context(e) for e in finding["evidence"]]})
            items[finding["id"]] = {"state": "open", "note": ""}
        write(self.file("problems"), data)
        write(self.file("items"), items)

    # ---- what is recorded --------------------------------------------------------

    def show_observe(self) -> None:
        data = read(self.audit / "observe.json")
        if not data or not isinstance(data.get("calls"), list):
            raise Bad(".repo-audit/observe.json has no calls")
        errors, seen = [], set()

        def quoted(name: str, e: dict) -> None:
            path = (self.repo / str(e.get("file"))).resolve()
            if not path.is_relative_to(self.repo) or not path.is_file():
                return errors.append(f"{name}: {e.get('file')} does not exist")
            text, line = path.read_text(encoding="utf-8", errors="replace").splitlines(), e.get("line")
            quote = " ".join(str(e.get("quote") or "").split())
            if not isinstance(line, int) or len(quote) < 6 or quote not in " ".join(" ".join(text[max(0, line - 4):line + 3]).split()):
                found = [n for n, row in enumerate(text, 1) if quote and quote in " ".join(row.split())]
                errors.append(f"{name}: quote not found near {e['file']}:{line}" + (f"; it is on line {found[0]}" if found else ""))

        for call in data["calls"]:
            name = call.get("id") or "a call without id"
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", call.get("id") or "") or name in seen or not call.get("name"):
                errors.append(f"{name}: needs its own id of small letters, digits and hyphens, and a name")
            seen.add(name)
            quoted(name, call)
            for field in FIELDS:
                got = (call.get("fields") or {}).get(field) or {}
                if got.get("state") not in ("recorded", "partly", "missing"):
                    errors.append(f"{name}: {field} must be recorded, partly or missing")
                elif got["state"] != "missing":
                    quoted(f"{name}, {field}", got)
        if errors:
            raise Bad("what is recorded does not match the code:\n" + "\n".join(errors))
        write(self.file("observe"), data)

    def call(self, key: str) -> dict:
        found = next((c for c in (read(self.file("observe")) or {}).get("calls", []) if c["id"] == key), None)
        if not found:
            raise Bad(f"there is no AI call {key!r}")
        return found

    def add_problem(self, key: str, note: str, place: dict, **finding) -> None:
        """Tracing or an eval that the person asked for on the page, so planning starts at once."""
        data, items = read(self.file("problems"), {"findings": []}), self.items()
        if items.get(key, {}).get("state") not in (None, "solved"):
            raise Bad("this is already on the map of problems")
        data["findings"] = [f for f in data["findings"] if f["id"] != key]
        number = max((f["number"] for f in data["findings"]), default=0) + 1
        evidence = self.context({k: place[k] for k in ("file", "line", "quote")})
        data["findings"].append({"id": key, "number": number, "asked": True, "evidence": [evidence]} | finding)
        items[key] = {"state": "planning", "note": note, "since": time.time(), "runs": []}
        write(self.file("problems"), data)
        write(self.file("items"), items)
        self.update(phase="problems", finish=False)

    def record_more(self, key: str, note: str) -> None:
        call = self.call(key)
        lacks = [k for k in FIELDS if call["fields"][k]["state"] != "recorded"]
        if not lacks:
            raise Bad("everything is recorded for this call")
        names = ", ".join(FIELDS[k] for k in lacks)
        self.add_problem(f"record-{key}", note, call, area="observability", severity="medium" if {"input", "output"} & set(lacks) else "low",
                         title=f"{call['name']} does not fully record: {names}",
                         why="When an answer is bad, nobody can see what led to it, and it cannot become an example for an eval.",
                         action=f"Record {names} for every call, with the tracing the project already uses, or OpenTelemetry if it has none.", fix="Record what is missing for this call")

    # ---- the person and one feature --------------------------------------------------

    def record_feature(self, body: dict, note: str) -> None:
        act, key = body.get("act"), body.get("feature")
        feature = Feature(self.repo, key)
        if act == "start":
            call = self.call(key)
            if feature.file("feature.json").is_file():
                raise Bad("this feature has been started")
            if not str(body.get("good") or "").strip():
                raise Bad("write what a good answer is first")
            made = body.get("made") is True  # no users yet, so Claude generates everything
            return feature.update(name=call["name"], file=call["file"], line=call["line"], quote=call["quote"], good=str(body["good"]).strip()[:4000], made=made,
                                  since=time.time(), note=note, **({"state": "ready", "generate": time.time()} if made else {"state": "collecting", "from": self.origin(body)}))
        info, by = feature.info, self.role(self.state())
        state = info["state"]
        if act == "good" and note:
            feature.update(good=note)
        elif act in ("revise", "reply") and note and state in ("script", "stuck"):
            feature.update(state="collecting", since=time.time(), note=note)
        elif act == "ran" and state == "script":
            feature.update(state="ready", taken=feature.take(self.audit / f"export/{key}.jsonl") | {"at": time.time()}, problem="")
        elif act == "more" and state == "ready" and info.get("script"):
            feature.update(state="script")
        elif act == "collect" and state == "ready":  # real answers, or a dataset the project had, join what is there
            feature.update(state="collecting", since=time.time(), note=note, made=False, **{"from": self.origin(body)})
        elif act == "generate" and state == "ready":
            feature.update(generate=time.time(), since=time.time(), note=note, problem="")
        elif act == "add" and state == "ready":
            feature.write_own(body.get("example") or {}, by)
        elif act == "judge" and state == "ready":
            feature.judge(body.get("case"), body.get("verdict"), note, by)
        elif act == "reopen" and state == "ready":
            feature.reopen(body.get("case"))
        elif act == "review" and state == "ready":
            feature.review(body.get("case"), body.get("verdict"), note, body.get("example") or {}, by)
        elif act == "clean" and state == "ready":
            feature.confirm_clean()
        elif act == "draft" and state == "ready":
            if not feature.open(feature.cases()):
                raise Bad("every answer has a verdict already")
            feature.update(draft=time.time(), problem="")
        elif act == "drop" and state in ("script", "stuck"):
            if key in ((self.plan.data or {}).get("calls") or []) and not (feature.cases() or feature.examples()):
                raise Bad("your plan needs these answers. Skip that part of the plan instead")
            feature.drop()
        elif act == "example" and state == "ready":
            feature.decide(body.get("case"), body.get("example") or {})
        elif act == "skip" and state == "ready":
            feature.decide(body.get("case"), None)
        elif act in ("edit", "remove") and state == "ready":
            feature.change(body.get("case"), (body.get("example") or {}) if act == "edit" else None, note, by)
        elif act == "suggest" and state == "ready":
            feature.update(suggest=time.time(), problem="")
        elif act == "evaluate" and state == "ready":
            if not sum(e["split"] == "test" for e in feature.examples()):
                raise Bad("approve some test examples first")
            if info.get("command"):
                return feature.update(evaluate=time.time(), problem="")
            self.add_problem(f"eval-{key}", note, info, area="eval", severity="medium", title=f"{info['name']} has no eval from your reviewed answers",
                             why="Without it nobody can tell whether a change to the prompt or the model made the answers worse.",
                             action="Write an eval that runs the feature on the approved test examples and grades each answer in code.", fix="Build the eval from the approved examples")
        elif act == "miss":
            example = feature.spend(body.get("case"))
            self.add_found([{"id": f"miss-{example['id']}", "area": "bug", "severity": "medium", "title": f"{info['name']} fails: {example['input'][:80]}",
                             "why": f"The answer is not good. A good answer: {example['expected']}", "fix": "Fix the cause of this failed example",
                             "action": "Find why this answer fails and fix the cause, not only this case. Then run the eval again.",
                             "evidence": [{k: info[k] for k in ("file", "line", "quote")}]}], "by the eval")
        elif act == "grader":
            wrong = (lines(feature.file("runs.jsonl")) or [{}])[-1].get("disagree")
            if not wrong:
                raise Bad("the grader agrees with you")
            self.add_problem(f"grader-{key}", note, info, area="eval", severity="medium", title=f"The grader for {info['name']} disagrees with you",
                             why=f"It gives another verdict than you on {len(wrong)} approved examples, so its score cannot be trusted yet.",
                             action="Compare its verdicts with the tuning examples and correct the grader. Do not open the test examples.", fix="Correct the grader")
        else:
            raise Bad("this is not possible now, or it needs a note")

    @staticmethod
    def origin(body: dict) -> str:
        return "existing" if body.get("from") == "existing" else "production"

    # ---- Claude's side of a problem ----------------------------------------------

    def job(self, ahead: bool = True) -> dict | None:
        """The oldest thing the person asked for that is not finished yet. A new audit replaces the rest, so it comes first.
        `ahead` prepares the questions of a plan while the person still reads the audit."""
        if asked := self.state().get("asked"):
            return {"do": "audit", "note": asked["note"], "how": "Follow the audit skill (repo-evals-auditor:audit), steps 1 and 2, on the page that is open: "
                    "begin with audit_session.py start, then 'guide.py open' with --new and --no-browser. The person chose this on the page, so do not ask again. "
                    "After 'guide.py problems', run 'next' again."}
        waiting = [(i["since"], k, i) for k, i in self.items().items() if i["state"] in JOBS]
        if planned := self.plan.job(ahead):
            waiting.append((planned[0], "", planned[1]))
        for feature in features(self.repo):
            info = feature.info
            base = {"feature": feature.id, "good": info["good"], "file": info["file"], "line": info["line"]}
            if info["state"] == "collecting":
                waiting.append((info["since"], feature.id, base | {"do": "collect", "from": info.get("from", "production"), "note": info["note"]}))
            if info.get("generate"):
                waiting.append((info["generate"], feature.id, base | {"do": "generate", "note": info["note"], "there are": feature.size()}))
            if info.get("suggest"):
                waiting.append((info["suggest"], feature.id, base | {"do": "suggest"}))
            if info.get("draft"):
                waiting.append((info["draft"], feature.id, base | {"do": "draft"}))
            if info.get("evaluate"):
                waiting.append((info["evaluate"], feature.id, base | {"do": "evaluate", "command": info["command"]}))
        for sheet in sheets(self.repo):
            if (data := sheet.data)["state"] == "correcting" and not self.plan.holds(sheet):
                waiting.append((data["since"], sheet.id, {"do": "correct-rows", "list": sheet.id, "question": data["question"], "file": data["file"], "wrong rows": sheet.wrong(),
                                                          "all rows": [{k: r[k] for k in ("id", "title", "show", "link") if k in r} for r in data["rows"]]}))
            if data.get("draft"):
                waiting.append((data["draft"], sheet.id, {"do": "draft", "list": sheet.id, "question": data["question"], "file": data["file"], "rows": [r for r in data["rows"] if not data["marks"].get(r["id"])]}))
        if waiting:
            _, key, item = min(waiting, key=lambda w: w[:2])
            if "do" in item:
                return item
            return {"do": JOBS[item["state"]], "finding": key, "note": item["note"]} | {
                k: item[k] for k in ("option", "plan", "question") if item.get(k)} | (
                {"commit": item["change"]["commit"]} if item.get("change") else {})
        return {"do": "finish"} if self.state()["finish"] else None

    def move(self, key: str, expected: tuple, **changes) -> None:
        with self.locked():
            items = self.items()
            if key not in items:
                raise Bad(f"there is no problem {key!r}")
            if items[key]["state"] not in expected:
                raise Bad(f"{key} is {items[key]['state']!r}; this needs {' or '.join(expected)}")
            items[key] |= changes
            write(self.file("items"), items)
            self.update(message="")

    def show_plan(self, key: str) -> None:
        plan = read(self.audit / "plans" / f"{Path(key).name}.json")
        missing = [k for k in ("change", "files", "check") if not (plan or {}).get(k)]
        if missing:
            raise Bad(f".repo-audit/plans/{key}.json lacks {', '.join(missing)}")
        self.move(key, ("planning",), state="approve", plan=plan, note="", question="")

    def show_change(self, key: str, commit: str, summary: str) -> None:
        change = self.change(commit, summary)
        planned = (self.items().get(key, {}).get("plan") or {}).get("files", [])
        change["unplanned"] = [name for name in change.pop("touched") if name not in planned]
        self.move(key, ("fixing",), state="review", note="", question="", change=change)

    def change(self, commit: str, summary: str, most: int = 200_000) -> dict:
        """What a commit changed, as git holds it and not as somebody describes it."""
        if not re.fullmatch(r"[0-9a-f]{7,40}", commit or ""):
            raise Bad("--commit must be a commit id")

        def git(*args) -> str:
            shown = subprocess.run(["git", "-C", self.repo, "show", "--format=", "--no-color", "--no-ext-diff", "--no-renames", *args, commit],
                                   capture_output=True, text=True, errors="replace", encoding="utf-8")
            if shown.returncode:
                raise Bad(f"git cannot show {commit}: {shown.stderr.strip()}")
            return shown.stdout

        diff, inside = git(), self.git("rev-parse", "--show-prefix").strip()  # the audit may cover one folder of a repository
        return {"commit": commit, "summary": summary or "", "diff": diff[:most], "cut": len(diff) > most,
                "touched": [name.removeprefix(inside) for name in git("--name-only").splitlines() if name]}

    # ---- the person's side ---------------------------------------------------------

    def ask_audit(self, act: str, drop: bool, note: str) -> None:
        """The person asks for an audit on the page, the first one or a new one, or takes that back."""
        state, plan = self.state(), self.plan.data
        asked = state.get("asked")
        if act == "cancel":
            if not asked or asked.get("taken"):
                raise Bad("Claude has begun the audit already" if asked else "no audit was asked for")
            return self.update(asked=None)
        if act != "run" or asked or state["phase"] == "map":
            raise Bad("an audit is under way already")
        # Reading for questions, drawing and summaries can be dropped. Work on files must not stop halfway.
        if (job := self.job()) and job["do"] not in ("questions", "draw", "close", "finish"):
            raise Bad("Claude is working on something else now. Ask for the audit when it is your turn again")
        under_way = bool(plan and plan["phase"] == "work")
        if under_way and not drop:
            raise Bad("a plan is under way. Say first that it can be put aside")
        self.update(asked={"since": time.time(), "note": note, "drop": under_way}, finish=False)

    def record(self, body: dict, source: str) -> None:
        self.take(body, source)
        self.report()
        self.plan.refresh()

    def take(self, body: dict, source: str) -> None:
        note = str(body.get("note") or "").strip()[:4000]
        with self.locked():
            state = self.state()
            if "ok" in body:
                if not state["waiting"] or body.get("ask", state["ask"]) != state["ask"]:
                    raise Bad("this question is no longer open")
                if body["ok"] not in (True, False) or (body["ok"] is False and not note):
                    raise Bad("say whether the map is right, and what is wrong if it is not")
                write(self.file("mapanswer"), {"ok": body["ok"], "note": note, "source": source})
                return self.update(waiting=False, message="Reading your answer")
            if body.get("audit"):
                return self.ask_audit(body["audit"], body.get("drop") is True, note)
            if state.get("asked"):
                raise Bad("a new audit is about to start. Take that back first")
            if state["phase"] in ("none", "map"):
                raise Bad("there is no audit yet" if state["phase"] == "none" else "the problems are not ready yet")
            if body.get("plan"):
                return self.plan.record(body, note)
            if body.get("role") in ("developer", "specialist"):
                return self.update(role=body["role"])
            if body.get("list"):
                Sheet(self.repo, body["list"]).record(body.get("act"), body, note, self.role(state))
                return self.update(finish=False)
            if (body.get("observe") or body.get("act") == "start") and state.get("mode") == "audit" and (self.plan.data or {"phase": "audit"})["phase"] == "audit":
                raise Bad("the audit only reads. The implement skill builds tracing, datasets and evals")
            if body.get("feature"):
                self.record_feature(body, note)
                return self.update(finish=False)
            if body.get("observe"):
                return self.record_more(body["observe"], note)
            if body.get("finish") is True:
                return self.update(finish=True)

            items, key, act = self.items(), body.get("finding"), body.get("act")
            if key not in items:
                raise Bad(f"there is no problem {key!r}")
            item = items[key]
            if body.get("seen", item["state"]) != item["state"]:
                raise Bad("this problem has moved on; look at it again")
            finding = next(f for f in read(self.file("problems"))["findings"] if f["id"] == key)
            allowed = ACTIONS.get(item["state"], {}) if finding.get("asked") else FOUND.get(item["state"], ACTIONS.get(item["state"], {}))
            if act not in allowed:
                raise Bad(f"{act!r} is not possible now; choose from {', '.join(allowed) or 'nothing'}")
            if act in NEEDS_NOTE and not note:
                raise Bad("this needs a note")
            if act == "fix":
                if key in ((planned := self.plan.data) or {}).get("scope", []) and planned["phase"] in ("asking", "planning", "approve"):
                    raise Bad("this is in the plan that is being made; solve it there")
                item["runs"] = []
            if act == "redo":  # results of the version that is being replaced
                item["runs"] = [r for r in item.get("runs", []) if r["should_fail"]]
            item |= {"state": allowed[act] or item["from"], "note": note, "since": time.time()}
            write(self.file("items"), items)
            self.update(phase="problems", finish=False)


def make_handler(guide: Guide, key: str, seen: list):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self' 'unsafe-inline'; connect-src 'self'; font-src 'self'; img-src data:; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self) -> bool:
            # The host check stops another site from reaching this port under its own name.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost") and secrets.compare_digest(self.headers.get("X-Key") or "", key)

        def do_GET(self):
            if self.path == "/":
                return self.reply(200, PAGE.read_bytes(), "text/html")
            if self.path in FILES:
                file, kind = FILES[self.path]
                return self.reply(200, file.read_bytes(), kind)
            if self.path not in ("/data", "/calls"):
                return self.reply(404, b"{}")
            if not self.allowed():
                return self.reply(403, b"{}")
            seen[0] = time.time()
            if self.path == "/calls":
                return self.reply(200, json.dumps(guide.recorded()).encode())
            body = json.dumps(guide.bundle())  # in the order it was written: the texts of a row are read in that order
            version = hashlib.sha256(body.encode()).hexdigest()[:16]
            self.reply(200, json.dumps({"version": version, "data": json.loads(body)}).encode())

        def do_POST(self):
            if self.path != "/answer":
                return self.reply(404, b"{}")
            if not self.allowed():
                return self.reply(403, b"{}")
            size = int(self.headers.get("Content-Length") or 0)
            if size > 1_000_000:
                return self.reply(413, b"{}")
            try:
                guide.record(json.loads(self.rfile.read(size)), "page")
            except (Bad, ValueError, KeyError, TypeError, AttributeError) as error:
                return self.reply(400, json.dumps({"error": str(error)}).encode())
            self.reply(200, b"{}")

    return Handler


def serve(guide: Guide) -> None:
    key, seen = secrets.token_urlsafe(24), [time.time()]
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(guide, key, seen))
    server.daemon_threads = True
    path = guide.file("server")
    write(path, {"port": server.server_port, "key": key, "pid": os.getpid()})
    path.chmod(0o600)

    def watch():
        # Stop when nobody has looked for hours, or when `close` or a newer page replaced the file.
        while time.time() - seen[0] < IDLE_LIMIT and (read(path) or {}).get("key") == key:
            time.sleep(1)
        server.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever()


def open_page(guide: Guide, new: bool, browser: bool, drop_plan: bool = False, evaluating: bool = False) -> int:
    if new or not guide.file("state").is_file():
        guide.prepare()
        guide.reset(drop_plan, evaluating)
    if evaluating:
        with guide.locked():
            if (guide.plan.data or {}).get("phase") in ("before", "audit"):  # still empty; the next audit or plan brings it back
                guide.plan.path.unlink()
            guide.update(mode="data")
    address = guide.address()
    if not address:
        guide.file("server").unlink(missing_ok=True)
        flags = {"creationflags": 0x00000208} if os.name == "nt" else {"start_new_session": True}
        subprocess.Popen([sys.executable, __file__, "serve", guide.repo], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        for _ in range(100):
            time.sleep(0.1)
            if address := guide.address():
                break
        else:
            raise Bad("the page did not start")
    if browser:
        webbrowser.open(address)
    print(f"The guide is open at {address}")
    return 0


def open_site(guide: Guide, browser: bool) -> bool:
    """Open the site on the finished audit, or on the button that asks for one. Says whether there is an audit."""
    if not guide.file("problems").is_file():
        found, state = guide.audit / "findings.json", read(guide.file("state"), {})
        # Findings from before the last start belong to an older audit, and the new one was never finished.
        if not found.is_file() or (guide.audit / "ACTIVE").is_file() or state.get("phase") == "none" or found.stat().st_mtime < state.get("begun", 0):
            with guide.locked():
                guide.idle()
                guide.plan.start()
            open_page(guide, False, browser)
            return False
        if not state:
            guide.reset()
        guide.show_problems()
    if not guide.file("observe").is_file() and (guide.audit / "observe.json").is_file():
        guide.show_observe()
    with guide.locked():
        guide.plan.start()
        guide.update(mode="audit")
    open_page(guide, False, browser)
    if not guide.file("observe").is_file():
        print("Nobody checked yet what each AI call records. Do that first: step 1.5 of the audit skill.")
    return True


def tell_data(guide: Guide) -> None:
    """What the annotate and collect skills find here: totals and labels, never texts."""
    for feature in features(guide.repo):
        wait = len(feature.open(feature.cases()))
        print(f"{feature.info['name']} ({feature.id}): {feature.headline()}" + (f" {wait} recorded answers wait to be judged." if wait else ""))
    for sheet in sheets(guide.repo):
        marks = sheet.data["marks"]
        print(f"List {sheet.data['title']!r}: {len(sheet.data['rows'])} rows, {len(marks)} with a verdict.")
    if not features(guide.repo) and not sheets(guide.repo):
        print("There is no data here yet" + (", and nobody mapped the AI calls." if not guide.file("observe").is_file() else ". The AI calls are on the page."))
    if (guide.plan.data or {}).get("phase") in ("asking", "planning", "work"):
        print("A plan of the implement skill is under way here. Its jobs come first.")


def open_audit(guide: Guide, browser: bool) -> int:
    """The audit skill opens the site before anything else, and hears what is on it. Nothing is begun or replaced here."""
    state, date = read(guide.file("state"), {}), lambda at: time.strftime("%Y-%m-%d at %H:%M", time.localtime(at))
    one_feature = state.get("mode", "audit") != "audit" and not guide.plan.data
    if state.get("phase") == "map":
        if not one_feature:
            with guide.locked():
                guide.plan.start()
        open_page(guide, False, browser)
        print(f"An audit is not finished here. It began on {date(state.get('begun', 0))}.")
    elif one_feature and not read(guide.file("problems"), {}).get("findings"):
        open_page(guide, False, browser)
        print("There is no audit here yet, only the review of one AI feature. Begin the audit with --new.")
    else:
        there = open_site(guide, browser)
        if guide.state().get("asked"):
            print("The person asked for an audit on the page. Run 'next': it prints their note.")
        elif there:
            print(f"The site shows the audit of {date(guide.audited())}. The person can run it again with a button there.")
        else:
            print("There is no audit here yet. Begin it with --new.")
    return 0


def ask_map(guide: Guide, wait: float) -> int:
    def unread() -> dict | None:
        answer = read(guide.file("mapanswer"))
        return answer if answer and not answer.get("read") else None

    # An answer can arrive between two waits; asking again would throw it away.
    if not guide.state()["waiting"] and not unread():
        guide.show_map()
        with guide.locked():
            guide.update(waiting=True, ask=guide.state()["ask"] + 1, message="")
    end = time.time() + wait
    while time.time() < end or unread():
        if not guide.state()["waiting"] and (answer := unread()):
            print(json.dumps(answer, indent=1, ensure_ascii=False))
            write(guide.file("mapanswer"), answer | {"read": True})
            return 0
        time.sleep(0.3)
    print("No answer yet. Run the same command again to keep waiting.")
    return NO_ANSWER


def next_job(guide: Guide, wait: float, ahead: bool) -> int:
    if guide.state()["phase"] == "map":
        raise Bad("show the problems first")
    end, beat, mine = time.time() + wait, guide.dir / "listening", secrets.token_hex(8)
    beat.write_text(mine)

    def replaced() -> bool:
        with contextlib.suppress(OSError):
            return beat.read_text() not in (mine, "")
        return False

    try:
        while True:
            if replaced():  # after /clear, the conversation that started this command is gone, and a new one asks
                print(json.dumps({"do": "nothing", "why": "a newer 'next' is waiting now, and it gets the job"}))
                return 0
            if job := guide.job(ahead):
                if job["do"] == "audit":
                    with guide.locked():
                        if not (asked := guide.state().get("asked")):
                            continue  # taken back in this moment
                        guide.update(asked=asked | {"taken": True})
                print(json.dumps(guide.plan.hand_out(job), indent=1, ensure_ascii=False))
                return 0
            if time.time() >= end:
                print("Nothing was asked yet. Run the same command again to keep waiting.")
                return NO_ANSWER
            beat.touch()  # tells the page that Claude will see a click at once
            time.sleep(0.3)
    finally:
        if not replaced():
            beat.unlink(missing_ok=True)


def show_script(guide: Guide, args) -> None:
    feature, path = Feature(guide.repo, args.feature), guide.repo / (args.file or "")
    if feature.info["state"] != "collecting":
        raise Bad("nobody asked for this script")
    if not path.is_file() or not args.command[1:] or not args.text:
        raise Bad("script needs a text, --file and the command after --")
    if not (args.says or "").strip():
        raise Bad("say with --says what the script prints when it worked, so that the person can compare")
    feature.update(state="script", problem="", script={"says": args.says.strip()[:300], "file": args.file, "text": path.read_text(encoding="utf-8"),
                                                       "about": args.text, "command": shlex.join(args.command[1:])})


def take_suggestions(guide: Guide, key: str) -> None:
    feature, path = Feature(guide.repo, key), guide.audit / f"suggested/{key}.jsonl"
    if not feature.info.get("suggest"):
        raise Bad("the person did not ask for suggestions")
    ids, rows = {c["id"] for c in feature.cases()}, lines(path)
    if not rows or any(r.get("case") not in ids or r.get("verdict") not in ("pass", "fail", "unsure") or not r.get("reason") for r in rows):
        raise Bad(f"each line of {path} needs a known case, a verdict (pass, fail or unsure) and a reason")
    with guide.locked():
        rewrite(feature.file("suggested.jsonl"), rows)
        feature.update(suggest=None)
    path.unlink()


def generate(guide: Guide, key: str, replace: bool) -> None:
    """Examples that an LLM wrote and judged. The person asked for them on the page, or approved a step that makes them."""
    feature, path = Feature(guide.repo, key), guide.audit / f"generated/{key}.jsonl"
    with guide.locked():
        known, part = feature.file("feature.json").is_file(), guide.plan.generating(key)
        if not part and not (known and feature.info.get("generate")):
            raise Bad("nobody asked for generated examples here: neither a step that is under way, with 'llm_data', nor the person on the page")
        if not (rows := lines(path)):
            raise Bad(f"write the examples to {path.relative_to(guide.repo).as_posix()} first")
        if not known:
            call = guide.call(key)
            feature.update(name=call["name"], file=call["file"], line=call["line"], quote=call["quote"], good=part["llm_data"]["good"], made=True, state="ready", since=time.time(), note="")
        size = feature.generate(rows, replace)
        feature.update(generate=None, problem="")
    path.unlink()  # whoever builds the grader must not find the test examples here
    print(json.dumps({"recorded as LLM-generated": size}, indent=1))


def show_list(guide: Guide, key: str) -> None:
    """A list that people marked as wrong in places, corrected after the plan."""
    sheet, path = Sheet(guide.repo, key), guide.audit / f"suggested/{key}.json"
    if sheet.data["state"] != "correcting" or guide.plan.holds(sheet):
        raise Bad("nobody asked to correct this list" if sheet.data["state"] != "correcting" else "a step of the plan corrects this list; close it with 'implement.py prepared'")
    if not (got := read(path)):
        raise Bad(f"write the whole list to {path.relative_to(guide.repo).as_posix()} first")
    if got.get("id") != key:
        raise Bad(f"a corrected list keeps its id, {key!r}")
    if errors := sheet.faults(got):
        raise Bad("this list cannot be shown yet:\n" + "\n".join(errors))
    with guide.locked():
        sheet.show(got, sheet.data["part"])
    path.unlink()


def take_draft(guide: Guide, feature: str, sheet: str) -> None:
    """Claude's verdicts as the first version of a dataset or a list, if the person asked for one."""
    thing = Sheet(guide.repo, sheet) if sheet else Feature(guide.repo, feature)
    if not (thing.data if sheet else thing.info).get("draft"):
        raise Bad("the person did not ask for a first version")
    path = guide.audit / f"suggested/{thing.id}.jsonl"
    if not (rows := lines(path)):
        raise Bad(f"write the verdicts to {path.relative_to(guide.repo).as_posix()} first")
    with guide.locked():
        done = thing.draft(rows)
        thing.update(draft=None)
    path.unlink()
    print(f"{done} verdicts are recorded, marked as judged by an LLM.")


def evaluate(guide: Guide, args) -> None:
    feature = Feature(guide.repo, args.feature)
    command = args.command[1:]
    if not command or not args.label:
        raise Bad("evaluate needs --label and the command after --")
    if args.folder:
        if not (guide.repo / args.folder).resolve().is_relative_to(guide.repo):
            raise Bad("--folder must be inside the repository")
        feature.update(folder=args.folder)
    print("Wrote", ", ".join(feature.publish()))
    run = feature.evaluate(command, args.label, args.wait, args.recorded_only)
    feature.update(evaluate=None, command=command, problem="")
    tuning = {e["id"] for e in feature.examples() if e["split"] == "tuning"}
    # Totals only for the test examples; the tuning ones may be read and worked on.
    print(json.dumps({"the data, say this wherever you give the score": run["data"], "who wrote the test examples": run["sources"], "who checked them last": run["checked"], "grader agrees with them": {"on test examples": run["grader"], "on tuning examples": run["tuning"]},
                      "tuning examples where it disagrees": [i for i in run["disagree"] if i in tuning],
                      "test examples that are near-copies of another": run["alike"], "scores": run.get("scores")}, indent=1))


def run_command(repo: Path, command: list, label: str, should_fail: bool, wait: float) -> dict:
    """Run a check and keep what really came out."""
    started = time.time()
    try:
        # Python on Windows would otherwise print in another encoding than the one it is read in.
        done = subprocess.run(command, cwd=repo, capture_output=True, text=True, errors="replace", timeout=wait, encoding="utf-8",
                              env=os.environ | {"PYTHONIOENCODING": "utf-8"})
        code, output = done.returncode, done.stdout + done.stderr
    except FileNotFoundError:
        code, output = 127, f"{command[0]}: not found"
    except subprocess.TimeoutExpired:
        code, output = 124, f"stopped after {wait:.0f} seconds"
    print(output[-6000:])
    return {"label": label, "command": " ".join(command), "code": code, "should_fail": should_fail,
            "output": output[-6000:], "seconds": round(time.time() - started, 1)}


def run_check(guide: Guide, args) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command or not args.finding or not args.label:
        raise Bad("run needs --finding, --label and a command after --")
    if guide.items().get(args.finding, {}).get("state") != "fixing":
        raise Bad(f"{args.finding} has no approved plan being worked on")
    run = run_command(guide.repo, command, args.label, args.should_fail, args.wait)
    guide.move(args.finding, ("fixing",), runs=guide.items().get(args.finding, {}).get("runs", []) + [run])
    return run["code"]


def main() -> int:
    utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["open", "say", "ask", "problems", "next", "plan", "run", "change",
                                           "undone", "stuck", "done", "examples", "observe", "script", "generate", "listed", "suggested", "drafted", "evaluate", "answer", "close", "serve"])
    parser.add_argument("repo", type=Path)
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument("--new", action="store_true")
    parser.add_argument("--data", "--evaluate", action="store_true", dest="data")
    parser.add_argument("--drop-plan", action="store_true")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--finding")
    parser.add_argument("--commit")
    parser.add_argument("--summary")
    parser.add_argument("--label")
    parser.add_argument("--feature")
    parser.add_argument("--file")
    parser.add_argument("--list")
    parser.add_argument("--says")
    parser.add_argument("--folder")
    parser.add_argument("--recorded-only", action="store_true")
    parser.add_argument("--should-fail", action="store_true")
    parser.add_argument("--wait", type=float, default=540)
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:cut])
    args.command = argv[cut:]
    guide = Guide(args.repo)
    try:
        if not guide.repo.is_dir():
            raise Bad(f"{guide.repo} is not a folder")
        if args.action == "open" and not args.new and not args.data:
            return open_audit(guide, not args.no_browser)
        if args.action == "open":
            done = open_page(guide, args.new, not args.no_browser, args.drop_plan, args.data)
            if args.data and not args.new:
                tell_data(guide)
            return done
        if args.action == "serve":
            serve(guide)
        elif args.action == "ask":
            if args.text != "map":
                raise Bad("only the map is asked this way: guide.py ask <repo> map")
            return ask_map(guide, args.wait)
        elif args.action == "next":
            return next_job(guide, args.wait, ahead=False)  # an audit is only an audit, until the person starts a plan
        elif args.action == "run":
            return run_check(guide, args)
        elif args.action == "close":
            guide.file("server").unlink(missing_ok=True)
            print("The guide is closed. Its answers are kept.")
        elif args.action == "answer":
            guide.record(json.loads(args.text), "chat")
            print("Recorded.")
        elif args.action == "observe":
            guide.show_observe()
        elif args.action == "script":
            show_script(guide, args)
        elif args.action == "generate":
            generate(guide, args.feature, args.replace)
        elif args.action == "listed":
            show_list(guide, args.list)
        elif args.action == "suggested":
            take_suggestions(guide, args.feature)
        elif args.action == "drafted":
            take_draft(guide, args.feature, args.list)
        elif args.action == "examples":
            print(json.dumps(Feature(guide.repo, args.feature).outline(), indent=1))
        elif args.action == "evaluate":
            evaluate(guide, args)
        elif args.action == "problems":
            guide.show_problems()
        elif args.action == "plan":
            guide.show_plan(args.finding or "")
        elif args.action == "change":
            guide.show_change(args.finding, args.commit, args.summary)
        elif args.action == "undone":
            guide.move(args.finding, ("undoing",), state="open", note="", change=None, plan=None, runs=[])
        elif args.action == "stuck":
            if not args.text:
                raise Bad("stuck needs the question")
            if args.feature:
                feature = Feature(guide.repo, args.feature)
                asked = feature.info["state"] == "collecting"
                feature.update(problem=args.text, suggest=None, draft=None, evaluate=None, generate=None, **({"state": "stuck"} if asked else {}))
                return 0
            before = guide.items().get(args.finding, {}).get("state")
            guide.move(args.finding, tuple(JOBS), state="stuck", question=args.text, **{"from": before})
        else:
            with guide.locked():
                guide.update(message=args.text, **({"phase": "done", "finish": False} if args.action == "done" else {}))
        if args.action != "say":
            guide.report()
            guide.plan.refresh()
        if args.action in ("observe", "script", "problems", "plan", "change", "stuck"):
            print("Shown to the person.")
        return 0
    except (Bad, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
