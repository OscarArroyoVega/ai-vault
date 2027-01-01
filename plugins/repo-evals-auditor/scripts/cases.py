"""Recorded answers of one AI feature: stored, judged by a person, turned into eval examples, scored.

Everything lives in .repo-audit/cases/<feature>/, which git ignores:
    feature.json      what it is, what a good answer is, and where the work stands
    cases.jsonl       recorded answers, personal data masked; deleted after KEEP_DAYS
    labels.jsonl      what was said about them and by whom, one line each, never rewritten
    suggested.jsonl   Claude's own verdicts, only if the person asked for them
    examples.jsonl    what was approved; written to evals/<feature>/ for git
    runs.jsonl        results of the eval

The first version of a dataset is a beta: judged by a developer, or by Claude if the person asks for that. It is enough to
build and try everything. Each example keeps who checked it last, and it stays a beta until a specialist did.

One exported answer is one JSON line. Only `input` and `output` are required:
    {"input": "...", "output": "...", "context": "...", "date": "2026-12-01T10:00:00Z", "version": "...",
     "request_id": "...", "conversation": "...", "signals": ["thumbs_down"], "source": "production",
     "trace": "http://127.0.0.1:6006/...", "facts": {"model": "...", "tokens": 812}}
"""
import datetime
import hashlib
import json
import math
import random
import re
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from find_llm_calls import redact
from scan_repo import similar_rows
from store import load, read, save, write

KEEP_DAYS = 30
NORMAL, FAILURES = 40, 20  # cases kept from one import
REPEAT_EVERY = 10
VERDICTS = ("pass", "fail", "unsure")
TEXTS = ("input", "output", "context")
RANK = {"claude": 0, "developer": 1, "specialist": 2}  # who checked something; a later check can count more
LINK = re.compile(r"https?://[^\s\"'<>]{1,500}")
DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}")
PERSONAL = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("number", re.compile(r"(?<![\w/.=-])\+?\(?\d(?:[ ()./-]{0,2}\d){8,18}(?![\w/=-])")),  # phones, cards, ids
]


class Bad(Exception):
    """A request or a file that cannot be used, with the reason for the reader."""


def mask(text: str) -> str:
    """Replace what a pattern can recognise. Names and addresses need a person's eye."""
    text = redact(text)[0]
    for name, pattern in PERSONAL:
        text = pattern.sub(lambda m: m[0] if name == "number" and DATE.search(m[0]) else f"[{name}]", text)
    return text


def digest(*parts) -> str:
    return hashlib.sha256("\n".join(map(str, parts)).encode()).hexdigest()[:12]


def interval(passed: int, total: int) -> tuple[float, float]:
    """Wilson 95% interval: where the true rate probably is, given this few cases."""
    if not total:
        return 0.0, 1.0
    z, rate = 1.96, passed / total
    middle = (rate + z * z / 2 / total) / (1 + z * z / total)
    half = z * math.sqrt(rate * (1 - rate) / total + z * z / 4 / total / total) / (1 + z * z / total)
    return max(0.0, middle - half), min(1.0, middle + half)


def score(results: list) -> dict:
    passed = sum(r["passed"] for r in results)
    low, high = interval(passed, len(results))
    return {"passed": passed, "total": len(results), "low": round(low, 3), "high": round(high, 3)}


def lines(path: Path) -> list:
    return [json.loads(line) for line in load(path).split("\n") if line.strip()]


def rewrite(path: Path, rows: list) -> None:
    save(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


class Feature:
    """The cases of one AI feature."""

    def __init__(self, repo: Path, name: str):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", name or ""):
            raise Bad("a feature id has only small letters, digits and hyphens")
        self.repo, self.id = repo, name
        self.dir = repo / ".repo-audit/cases" / name

    def file(self, name: str) -> Path:
        return self.dir / name

    @property
    def info(self) -> dict:
        info = read(self.file("feature.json"))
        if info is None:
            raise Bad(f"there is no feature {self.id!r}")
        return info

    @property
    def committed(self) -> Path:
        return self.repo / (self.info.get("folder") or f"evals/{self.id}")

    def update(self, **changes) -> None:
        path = self.file("feature.json")
        write(path, read(path, {"id": self.id}) | changes)

    # ---- recorded answers ------------------------------------------------------

    def expire(self) -> None:
        """Delete answers that were kept long enough, with everything said about them."""
        limit = time.time() - KEEP_DAYS * 86400
        rows = lines(self.file("cases.jsonl"))
        kept = [r for r in rows if r["imported"] > limit]
        if len(kept) == len(rows):
            return
        ids = {r["id"] for r in kept}
        rewrite(self.file("cases.jsonl"), kept)
        for name in ("labels.jsonl", "suggested.jsonl"):
            rewrite(self.file(name), [r for r in lines(self.file(name)) if r["case"] in ids])
        examples = {e["id"] for e in self.examples()}
        runs = lines(self.file("runs.jsonl"))
        for run in runs:  # the scores stay; answers do not outlive their case unless it was approved
            run["results"] = [r for r in run["results"] if r["id"] in ids | examples]
        rewrite(self.file("runs.jsonl"), runs)

    def cases(self) -> list:
        self.expire()
        return lines(self.file("cases.jsonl"))

    def take(self, export: Path) -> dict:
        """Import an export: a random sample of everything, and apart from it some known failures."""
        if not export.is_file():
            raise Bad(f"{export.name} is not there yet; run the script first")
        rows, skipped, seen = [], 0, {c["id"] for c in self.cases()} | {e["id"] for e in self.examples()}
        for number, line in enumerate(export.read_text(encoding="utf-8").split("\n"), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise Bad(f"line {number} of {export.name} is not JSON") from None
            if not isinstance(row, dict) or "input" not in row or row.get("output") is None:
                raise Bad(f"line {number} of {export.name} lacks input or output")
            if not str(row["input"] or "").strip():  # nothing was asked, so there is nothing to judge
                skipped += 1
                continue
            text = {k: row[k] if isinstance(row.get(k), str) else json.dumps(row[k], indent=1, ensure_ascii=False)
                    for k in TEXTS if row.get(k) is not None}
            # Words in front, because tools that look for leaked keys refuse bare hexadecimal strings.
            key = "case-" + digest(row.get("request_id") or "", text["input"], text["output"])
            if key in seen:
                continue
            seen.add(key)
            rows.append({k: mask(v) for k, v in text.items()} | {
                "id": key, "source": "made" if row.get("source") == "made" else "production",
                "date": str(row.get("date") or "")[:25], "version": mask(str(row.get("version") or ""))[:100],
                "group": "talk-" + digest(row.get("conversation") or key), "signals": [str(s)[:40] for s in row.get("signals") or []][:5]}
                | ({"trace": row["trace"]} if LINK.fullmatch(str(row.get("trace") or "")) else {})
                | ({"facts": {str(k)[:30]: mask(str(v))[:80] for k, v in list(row["facts"].items())[:6]}} if isinstance(row.get("facts"), dict) else {}))
        if not rows:
            raise Bad(f"{export.name} holds no new answers")
        pick = random.Random(digest(*(r["id"] for r in rows)))
        normal = {r["id"] for r in pick.sample(rows, min(NORMAL, len(rows)))}
        failures = [r for r in rows if r["signals"] and r["id"] not in normal]
        failures = {r["id"] for r in pick.sample(failures, min(FAILURES, len(failures)))}
        chosen = [r | {"pool": "normal" if r["id"] in normal else "failure", "imported": time.time()}
                  for r in rows if r["id"] in normal | failures]
        pick.shuffle(chosen)
        for row in chosen:
            append(self.file("cases.jsonl"), row)
        export.unlink()  # the raw file still holds the personal data
        return {"read": len(rows), "normal": len(normal), "failure": len(failures), "skipped": skipped}

    # ---- the person's judgement --------------------------------------------------

    def labels(self) -> list:
        return lines(self.file("labels.jsonl"))

    def said(self, labels: list | None = None) -> dict:
        """The present verdict on each case, the latest last. A later word replaces an earlier one, and a case can be taken up again."""
        out = {}
        for x in self.labels() if labels is None else labels:
            if x.get("reopened") or x.get("verdict") and not x.get("repeat"):
                out.pop(x["case"], None)
                if not x.get("reopened"):
                    out[x["case"]] = x
        return out

    def decided(self, labels: list | None = None, examples: list | None = None) -> set:
        """The cases that became an example, or were left out or taken out."""
        out = {e["id"] for e in (self.examples() if examples is None else examples)}
        for x in self.labels() if labels is None else labels:
            if x.get("decision"):
                out.add(x["case"])
            elif x.get("reopened"):
                out.discard(x["case"])
        return out

    def open(self, cases: list, labels: list | None = None, examples: list | None = None) -> list:
        """Cases that no person judged yet. Where Claude was not sure, a person still has to look."""
        labels = self.labels() if labels is None else labels
        said, decided, back = self.said(labels), self.decided(labels, examples), {x["case"] for x in labels if x.get("reopened")}
        left = [c for c in cases if c["id"] not in said or said[c["id"]].get("by") == "claude" and c["id"] not in decided]
        return sorted(left, key=lambda c: c["id"] not in back)  # what the person took up again comes first

    def unseen(self, role: str, labels: list | None = None, examples: list | None = None) -> list:
        """Examples that somebody with less knowledge checked last, and that this person did not see yet."""
        said = self.said(labels)
        return [e for e in (self.examples() if examples is None else examples) if RANK[e.get("checked", "developer")] < RANK[role] and RANK[said.get(e["id"], {}).get("by", "claude")] < RANK[role]]

    def now(self, role: str = "developer") -> dict | None:
        """What the person does next: judge a case, decide whether it becomes an example, or check an example again."""
        cases, labels, examples = self.cases(), self.labels(), self.examples()
        said, decided = self.said(labels), self.decided(labels, examples)
        by_id = {c["id"]: c for c in cases}
        own = [x for x in said.values() if x.get("by") != "claude" and x["case"] in by_id]
        if own and own[-1]["verdict"] != "unsure" and own[-1]["case"] not in decided:
            last = own[-1]
            hint = next((s for s in lines(self.file("suggested.jsonl")) if s["case"] == last["case"]), None)
            return {"step": "example", "case": by_id[last["case"]], "label": last, "suggested": hint}
        if role == "developer":
            repeats = {x["case"] for x in labels if x.get("repeat")}
            mine = [x["case"] for x in own if x.get("by", "developer") == role]
            if len(mine) // REPEAT_EVERY > len(repeats) and (again := next((c for c in mine if c not in repeats), None)):
                # Shown like any other case, so that the person judges it afresh.
                return {"step": "judge", "case": by_id[again]}
        judge, review = next(iter(self.open(cases, labels, examples)), None), next(iter(self.unseen(role, labels, examples)), None)
        if review and (role == "specialist" or not judge):  # the examples decide the score, so a specialist begins there
            shown = {"signals": [], "date": ""} | by_id.get(review["id"], {}) | {k: review.get(k) or "" for k in ("id", *TEXTS, "source", "pool", "version")}
            return {"step": "review", "case": shown, "before": {k: review.get(k) for k in ("verdict", "why", "expected")} | {"by": review.get("checked", "developer")}}
        return {"step": "judge", "case": judge} if judge else None

    def judge(self, case: str, verdict: str, note: str, by: str = "developer") -> None:
        now = self.now(by)
        if not self.info.get("good"):
            raise Bad("write what a good answer is first")
        if not now or now["step"] != "judge" or now["case"]["id"] != case:
            raise Bad("this case has moved on; look at it again")
        self.sound(verdict, note)
        repeat = self.said().get(case, {"by": "claude"}).get("by") != "claude"
        append(self.file("labels.jsonl"), {"case": case, "verdict": verdict, "note": mask(note), "by": by, "at": time.time()}
               | ({"repeat": True} if repeat else {}))
        if self.info.get("draft") and not self.open(self.cases()):
            self.update(draft=None)  # the person was faster, so Claude has nothing to label and nothing to read

    @staticmethod
    def sound(verdict: str, note: str) -> None:
        if verdict not in VERDICTS:
            raise Bad("choose pass, fail or unsure")
        if verdict == "fail" and not note:
            raise Bad("say what is wrong with it")

    def reopen(self, case: str) -> None:
        """Take back a verdict, so that the case is judged again. An example is corrected instead, see `review`."""
        if case in {e["id"] for e in self.examples()}:
            raise Bad("this is an example already; correct it there")
        if case not in self.said() or case not in {c["id"] for c in self.cases()}:
            raise Bad("there is no verdict to take back")
        append(self.file("labels.jsonl"), {"case": case, "reopened": True, "at": time.time()})

    @staticmethod
    def texts(example: dict) -> dict:
        text = {k: str(example.get(k) or "").strip() for k in (*TEXTS, "expected")}
        if not (text["input"] and text["expected"]):
            raise Bad("an example needs the input and what a good answer does")
        if example.get("clean") is not True:
            raise Bad("confirm that no personal data is left")
        return text

    def add(self, shown: dict, text: dict, label: dict, clean: bool) -> None:
        # Tuning or test is settled here once, by conversation, so that nobody can pick it.
        sides = {e["group"]: e.get("side", e["split"]) for e in self.examples()}
        block, place = divmod(len(sides), 3)  # one conversation in three, at a place that is not predictable
        before = next((x["side"] for x in self.labels() if x["case"] == shown["id"] and x.get("side")), None)  # taken out once, and judged again
        side = sides.get(shown["group"]) or before or ("tuning" if int(digest(self.id, next(iter(sides), ""), block), 16) % 3 == place else "test")
        append(self.file("examples.jsonl"), {
            "id": shown["id"], **text, "verdict": label["verdict"], "why": label["note"], "checked": label.get("by", "developer"), "clean": clean,
            "split": side, "side": side, "group": shown["group"], "pool": shown["pool"],
            "source": shown["source"], "version": shown["version"], "approved": datetime.date.today().isoformat()})

    def decide(self, case: str, example: dict | None) -> None:
        """Approve the judged case as an example, with the person's own edits, or leave it out."""
        now = self.now()
        if not now or now["step"] != "example" or now["case"]["id"] != case:
            raise Bad("this case has moved on; look at it again")
        if example is not None:
            self.add(now["case"], self.texts(example), now["label"], True)
        append(self.file("labels.jsonl"), {"case": case, "decision": "example" if example else "skip", "at": time.time()})

    def draft(self, rows: list) -> int:
        """Claude's own verdicts as the first version of the dataset, so that the rest can be built. They never replace a person's."""
        waiting, done = {c["id"]: c for c in self.open(self.cases())}, 0
        for r in rows:
            if r.get("verdict") not in VERDICTS or not r.get("reason") or r["verdict"] != "unsure" and not r.get("personal") and not str(r.get("expected") or "").strip():
                raise Bad(f"{r.get('case')}: needs a verdict (pass, fail or unsure), a reason, and unless it is unsure or personal what a good answer does, as 'expected'")
        for r in rows:
            if not (case := waiting.pop(r.get("case"), None)):
                continue
            label = {"case": case["id"], "verdict": r["verdict"], "note": mask(str(r["reason"])), "by": "claude", "at": time.time()}
            append(self.file("labels.jsonl"), label)
            done += 1
            if r["verdict"] != "unsure" and not r.get("personal"):
                # A name that Claude overlooked must not reach git: for answers of real users, a person confirms that first.
                self.add(case, {k: case.get(k) or "" for k in TEXTS} | {"expected": mask(str(r["expected"]).strip())}, label, case["source"] == "made")
        if not done:
            raise Bad("none of these cases is waiting for a verdict")
        return done

    def examples(self) -> list:
        return lines(self.file("examples.jsonl"))

    def levels(self, split: str = "") -> dict:
        """How many examples were checked last by whom."""
        rows = [e.get("checked", "developer") for e in self.examples() if not split or e["split"] == split]
        return {k: rows.count(k) for k in RANK}

    def change(self, case: str, example: dict | None, reason: str, by: str = "developer") -> None:
        """Correct an approved example, or take it out. Its side stays, and so does the person's verdict."""
        rows = self.examples()
        row = next((e for e in rows if e["id"] == case), None)
        if not row:
            raise Bad("there is no such example")
        if example is None:
            if not reason:
                raise Bad("say why this example is taken out")
            rows.remove(row)
            append(self.file("labels.jsonl"), {"case": case, "decision": "skip", "side": row.get("side", row["split"]), "at": time.time()})
        else:
            row |= self.texts(example) | {"checked": by, "clean": True}
        rewrite(self.file("examples.jsonl"), rows)
        # Taking out a failing test example raises the score, so the log keeps that it happened.
        append(self.file("labels.jsonl"), {"case": case, "changed": "edited" if example else "removed", "reason": mask(reason), "by": by, "at": time.time()})

    def review(self, case: str, verdict: str, note: str, example: dict, by: str) -> None:
        """Check an example again: confirm it or correct it, also its verdict. What a specialist cannot tell is taken out."""
        rows = self.examples()
        row = next((e for e in rows if e["id"] == case), None)
        if not row:
            raise Bad("there is no such example")
        self.sound(verdict, note)
        said = {"case": case, "verdict": verdict, "note": mask(note), "by": by, "at": time.time()}
        if verdict == "unsure":
            if by == "specialist":
                self.change(case, None, note or "a specialist could not tell", by)
            return append(self.file("labels.jsonl"), said)
        why = mask(note) or (row["why"] if row["verdict"] == verdict else "")
        row |= self.texts(example) | {"verdict": verdict, "why": why, "checked": by, "clean": True}
        rewrite(self.file("examples.jsonl"), rows)
        append(self.file("labels.jsonl"), said)

    def confirm_clean(self) -> None:
        """The person read the examples that Claude made from real answers, and found no personal data in them."""
        rewrite(self.file("examples.jsonl"), [e | {"clean": True} for e in self.examples()])

    def validate(self) -> list[dict]:
        """What is wrong with the approved examples as a dataset. An error has to be corrected; a warning limits what a score means."""
        rows, out = self.examples(), []
        words = {e["id"]: frozenset(re.findall(r"\w+", e["input"].lower())) for e in rows}
        sides = {s: [e for e in rows if e["split"] == s] for s in ("tuning", "test")}

        def add(level: str, text: str, found: list) -> None:
            if found:
                out.append({"level": level, "text": text.format(n=len(found)), "cases": [e["id"] for e in found]})

        add("error", "Examples without a question, or without what a good answer does: {n}", [e for e in rows if not (e["input"].strip() and e["expected"].strip())])
        add("error", "Examples with something that looks like an email, a long number or a secret: {n}", [e for e in rows if any(mask(e.get(k) or "") != (e.get(k) or "") for k in (*TEXTS, "expected"))])
        add("error", "Examples of real users that no person read for names and addresses yet: {n}", [e for e in rows if e.get("clean") is False])
        add("error", "Test examples whose question is also, or almost, a tuning example: {n}. They cannot measure what was tuned on them",
            [e for e in sides["test"] if similar_rows([words[e["id"]]], [words[t["id"]] for t in sides["tuning"]])])
        add("warning", "Test examples that are nearly copies of another one, and so count double: {n}",
            [e for e in sides["test"] if similar_rows([words[e["id"]]], [words[t["id"]] for t in sides["test"] if t is not e])])
        if 0 < len(sides["test"]) < 20:
            out.append({"level": "warning", "text": f"Test examples: {len(sides['test'])}. Below about 20 a score says little", "cases": []})
        if sides["test"] and (bad := sum(e["verdict"] == "fail" for e in sides["test"])) < 5:
            out.append({"level": "warning", "text": f"Test examples that show a bad answer: {bad}. The grader needs at least 5 to be checked against", "cases": []})
        if made := [e for e in rows if e["source"] == "made"]:
            out.append({"level": "warning", "text": f"Invented questions: {len(made)} of {len(rows)}. Replace them with real ones when there are users", "cases": []})
        return out

    def spend(self, case: str) -> dict:
        """A test example that somebody will now fix by looking at it cannot measure that fix."""
        rows = self.examples()
        example = next((e for e in rows if e["id"] == case), None)
        if not example:
            raise Bad("there is no such example")
        example["split"] = "tuning"
        rewrite(self.file("examples.jsonl"), rows)
        return example

    def publish(self) -> list[str]:
        """Write the approved examples where git keeps them."""
        rows, names = self.examples(), []
        if any(e.get("clean") is False for e in rows):  # before anything is written: what is in git stays there
            raise Bad("some examples come from real users, and no person read them for names yet. The person does that on the Data tab, under 'To fix'")
        for split in ("tuning", "test"):
            path = self.committed / f"{split}.jsonl"
            rewrite(path, [{k: v for k, v in r.items() if k not in ("split", "side", "clean")} for r in rows if r["split"] == split])
            names.append(path.relative_to(self.repo).as_posix())
        ignored = subprocess.run(["git", "-C", self.repo, "check-ignore", *names], capture_output=True, text=True).stdout.split()
        return [f"{n} (git ignores this file)" if n in ignored else n for n in names]

    def outline(self) -> dict:
        """What Claude may know before it plans an eval: counts, and the tuning examples only."""
        rows = self.examples()
        tuning = self.repo / f".repo-audit/tuning/{self.id}.jsonl"
        rewrite(tuning, [r for r in rows if r["split"] == "tuning"])
        return {s: {"total": len(part)} | {k: dict(Counter(r[k] for r in part)) for k in ("verdict", "source", "pool")}
                for s in ("tuning", "test") if (part := [r for r in rows if r["split"] == s])} | {"read": str(tuning.relative_to(self.repo))}

    # ---- the eval --------------------------------------------------------------------

    def grade(self, command: list, cases: list, recorded: bool, limit: float) -> list:
        """Run the project's own eval on these cases and check that it answered for each of them."""
        with tempfile.TemporaryDirectory() as folder:
            source, out = Path(folder) / "cases.jsonl", Path(folder) / "results.jsonl"
            rewrite(source, cases)
            full = [*command, "--cases", str(source), "--out", str(out), *(["--recorded"] if recorded else [])]
            try:
                done = subprocess.run(full, cwd=self.repo, capture_output=True, text=True, errors="replace", encoding="utf-8", timeout=limit)
            except FileNotFoundError:
                raise Bad(f"{command[0]}: not found") from None
            except subprocess.TimeoutExpired:
                raise Bad(f"the eval was stopped after {limit:.0f} seconds") from None
            if done.returncode:
                raise Bad(f"the eval stopped with code {done.returncode}:\n{(done.stdout + done.stderr)[-3000:]}")
            results = lines(out)
        if sorted(r.get("id", "") for r in results) != sorted(c["id"] for c in cases):
            raise Bad("the eval must write exactly one result for each case")
        if broken := [r for r in results if r.get("error")]:
            raise Bad(f"{len(broken)} of {len(results)} cases could not run, so there is no score: {mask(str(broken[0]['error']))[:300]}")
        if any(not isinstance(r.get("passed"), bool) for r in results):
            raise Bad("each result needs 'passed': true or false")
        return [{"id": r["id"], "passed": r["passed"], "reason": mask(str(r.get("reason") or ""))[:500],
                 "output": mask(str(r.get("output") or ""))[:8000]} for r in results]

    def evaluate(self, command: list, label: str, limit: float, recorded_only: bool = False) -> dict:
        """Check the grader against the person's verdicts, then score the app on the test examples."""
        examples = self.examples()
        test = [e for e in examples if e["split"] == "test"]
        if not test:
            raise Bad("no test examples are approved yet")
        pool = {e["id"]: e["pool"] for e in test}
        blind = [{k: v for k, v in e.items() if k not in ("verdict", "why", "split", "side", "checked", "clean")} for e in examples]
        said = {e["id"]: e["verdict"] == "pass" for e in examples}
        check = self.grade(command, blind, True, limit)
        split = {e["id"]: e["split"] for e in examples}
        run = {"label": label, "at": time.time(), "command": " ".join(command), "commit": self.commit(), "grader": {
            kind: {"agree": sum(r["passed"] == said[r["id"]] for r in rows), "total": len(rows)}
            for kind in ("pass", "fail") if (rows := [r for r in check if said[r["id"]] == (kind == "pass") and split[r["id"]] == "test"])
        }, "disagree": [r["id"] for r in check if r["passed"] != said[r["id"]]], "results": [], "tuning": {
            "agree": sum(r["passed"] == said[r["id"]] for r in check if split[r["id"]] == "tuning"),
            "total": sum(s == "tuning" for s in split.values())},
            "alike": similar_rows([frozenset(re.findall(r"\w+", e["input"].lower())) for e in test]), "checked": self.levels("test")}
        if not recorded_only:
            hidden = [{k: v for k, v in e.items() if k != "output"} for e in blind if e["id"] in pool]
            run["results"] = self.grade(command, hidden, False, limit)
            run["scores"] = {name: score([r for r in run["results"] if pool[r["id"]] == name])
                             for name in ("normal", "failure") if name in pool.values()}
        append(self.file("runs.jsonl"), run)
        return run

    def commit(self) -> str:
        shown = subprocess.run(["git", "-C", self.repo, "describe", "--always", "--dirty"], capture_output=True, text=True)
        return shown.stdout.strip()

    # ---- what the page shows ------------------------------------------------------------

    def view(self, role: str = "developer") -> dict:
        labels, examples, runs = self.labels(), self.examples(), lines(self.file("runs.jsonl"))
        said = self.said(labels)
        first = {k: x["verdict"] for k, x in said.items()}
        again = [x for x in labels if x.get("repeat")]
        cases = self.cases()
        left = {c["id"] for c in self.open(cases, labels, examples)}
        pools, kept = {c["id"]: c["pool"] for c in cases}, {e["id"] for e in examples}
        judged = [{"passed": v == "pass"} for k, v in first.items() if v != "unsure" and pools.get(k) == "normal"]
        now, more = score(judged), len(judged) + 10
        wider = interval(round(now["passed"] / now["total"] * more), more) if judged else (0, 1)
        hints = {s["case"]: s["verdict"] for s in lines(self.file("suggested.jsonl"))}
        both = [k for k, x in said.items() if x.get("by") != "claude" and k in hints and x["verdict"] != "unsure" and hints[k] != "unsure"]
        texts = {e["id"]: {k: e[k] for k in ("input", "expected", "pool", "split")} for e in examples}
        return self.info | {
            "now": self.now(role), "cases": len(cases), "judged": len(cases) - len(left), "good_rate": now,
            "levels": self.levels(), "unseen": len(self.unseen(role, labels, examples)),
            # Words the person used before, to use again with one click.
            "reasons": list(dict.fromkeys(x["note"] for x in reversed(said.values()) if x["verdict"] == "fail" and x["note"] and len(x["note"]) <= 90 and x.get("by") != "claude"))[:5],
            "goals": list(dict.fromkeys(e["expected"] for e in reversed(examples) if len(e["expected"]) <= 200 and e.get("checked") != "claude"))[:4],
            "aside": [{k: c.get(k) or "" for k in ("id", *TEXTS, "source")} | {k: said[c["id"]].get(k) for k in ("verdict", "note")} | {"by": said[c["id"]].get("by", "developer")}
                      for c in cases if c["id"] in said and c["id"] not in kept],
            "gain": round((now["high"] - now["low"] - wider[1] + wider[0]) * 100, 1),
            "same": sum(first.get(x["case"]) == x["verdict"] for x in again), "again": len(again),
            "claude": {"agree": sum(first[k] == hints[k] for k in both), "total": len(both), "ready": len(hints)},
            "examples": {s: sum(e["split"] == s for e in examples) for s in ("tuning", "test")},
            "verdicts": {v: sum(e["verdict"] == v and e["split"] == "test" for e in examples) for v in ("pass", "fail")},
            "runs": [r | {"results": [x | texts[x["id"]] for x in r["results"] if not x["passed"] and x["id"] in texts],
                          "disagree": [texts[i] | {"id": i} for i in r["disagree"] if i in texts]} for r in runs[-1:]],
            "history": [{k: r.get(k) for k in ("label", "at", "commit", "scores")} for r in runs[-12:]],
            "approved": [{k: e.get(k) for k in ("id", *TEXTS, "expected", "verdict", "why", "split", "pool", "source", "approved")}
                         | {"checked": e.get("checked", "developer"), "clean": e.get("clean") is not False} for e in examples], "report": self.validate(),
            "removed": sum(x.get("changed") == "removed" for x in labels)}

    def drop(self) -> None:
        """The person does not need these answers after all. What was judged already stays."""
        if self.cases() or self.examples():
            return self.update(state="ready", problem="")
        self.file("feature.json").unlink()


def features(repo: Path) -> list[Feature]:
    folder = repo / ".repo-audit/cases"
    return [Feature(repo, p.parent.name) for p in sorted(folder.glob("*/feature.json"))]
