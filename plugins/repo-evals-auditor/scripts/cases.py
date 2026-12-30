"""Recorded answers of one AI feature: stored, judged by a person, turned into eval examples, scored.

Everything lives in .repo-audit/cases/<feature>/, which git ignores:
    feature.json      what it is, what a good answer is, and where the work stands
    cases.jsonl       recorded answers, personal data masked; deleted after KEEP_DAYS
    labels.jsonl      what the person said, one line each, never rewritten
    suggested.jsonl   Claude's own verdicts, only if the person asked for them
    examples.jsonl    what the person approved; written to evals/<feature>/ for git
    runs.jsonl        results of the eval

One exported answer is one JSON line. Only `input` and `output` are required:
    {"input": "...", "output": "...", "context": "...", "date": "2026-12-01T10:00:00Z", "version": "...",
     "request_id": "...", "conversation": "...", "signals": ["thumbs_down"], "source": "production"}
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
                "group": "talk-" + digest(row.get("conversation") or key), "signals": [str(s)[:40] for s in row.get("signals") or []][:5]})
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

    def now(self) -> dict | None:
        """What the person does next: judge a case, or decide whether it becomes an example."""
        cases, labels = self.cases(), self.labels()
        by_id = {c["id"]: c for c in cases}
        first = [x for x in labels if x.get("verdict") and not x.get("repeat")]
        decided = {x["case"] for x in labels if x.get("decision")}
        if first and first[-1]["verdict"] != "unsure" and first[-1]["case"] not in decided:
            last = first[-1]
            hint = next((s for s in lines(self.file("suggested.jsonl")) if s["case"] == last["case"]), None)
            return {"step": "example", "case": by_id[last["case"]], "label": last, "suggested": hint}
        repeats = [x["case"] for x in labels if x.get("repeat")]
        if len(first) // REPEAT_EVERY > len(repeats):
            # Shown like any other case, so that the person judges it afresh.
            return {"step": "judge", "case": by_id[next(x["case"] for x in first if x["case"] not in repeats)]}
        judged = {x["case"] for x in first}
        case = next((c for c in cases if c["id"] not in judged), None)
        return {"step": "judge", "case": case} if case else None

    def judge(self, case: str, verdict: str, note: str) -> None:
        now = self.now()
        if not self.info.get("good"):
            raise Bad("write what a good answer is first")
        if not now or now["step"] != "judge" or now["case"]["id"] != case:
            raise Bad("this case has moved on; look at it again")
        if verdict not in VERDICTS:
            raise Bad("choose pass, fail or unsure")
        if verdict == "fail" and not note:
            raise Bad("say what is wrong with it")
        repeat = any(x["case"] == case for x in self.labels())
        append(self.file("labels.jsonl"), {"case": case, "verdict": verdict, "note": mask(note), "at": time.time()}
               | ({"repeat": True} if repeat else {}))

    def decide(self, case: str, example: dict | None) -> None:
        """Approve the judged case as an example, with the person's own edits, or leave it out."""
        now = self.now()
        if not now or now["step"] != "example" or now["case"]["id"] != case:
            raise Bad("this case has moved on; look at it again")
        if example is not None:
            text = {k: str(example.get(k) or "").strip() for k in (*TEXTS, "expected")}
            if not (text["input"] and text["expected"]):
                raise Bad("an example needs the input and what a good answer does")
            if example.get("clean") is not True:
                raise Bad("confirm that no personal data is left")
            shown = now["case"]
            # Tuning or test is settled here once, by conversation, so that nobody can pick it.
            sides = {e["group"]: e.get("side", e["split"]) for e in self.examples()}
            block, place = divmod(len(sides), 3)  # one conversation in three, at a place that is not predictable
            side = sides.get(shown["group"]) or ("tuning" if int(digest(self.id, next(iter(sides), ""), block), 16) % 3 == place else "test")
            append(self.file("examples.jsonl"), {
                "id": case, **text, "verdict": now["label"]["verdict"], "why": now["label"]["note"],
                "split": side, "side": side, "group": shown["group"], "pool": shown["pool"],
                "source": shown["source"], "version": shown["version"], "approved": datetime.date.today().isoformat()})
        append(self.file("labels.jsonl"), {"case": case, "decision": "example" if example else "skip", "at": time.time()})

    def examples(self) -> list:
        return lines(self.file("examples.jsonl"))

    def change(self, case: str, example: dict | None, reason: str) -> None:
        """Correct an approved example, or take it out. Its side stays, and so does the person's verdict."""
        rows = self.examples()
        row = next((e for e in rows if e["id"] == case), None)
        if not row:
            raise Bad("there is no such example")
        if example is None:
            if not reason:
                raise Bad("say why this example is taken out")
            rows.remove(row)
        else:
            text = {k: str(example.get(k) or "").strip() for k in (*TEXTS, "expected")}
            if not (text["input"] and text["expected"]):
                raise Bad("an example needs the input and what a good answer does")
            if example.get("clean") is not True:
                raise Bad("confirm that no personal data is left")
            row |= text
        rewrite(self.file("examples.jsonl"), rows)
        # Taking out a failing test example raises the score, so the log keeps that it happened.
        append(self.file("labels.jsonl"), {"case": case, "changed": "edited" if example else "removed", "reason": mask(reason), "at": time.time()})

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
        for split in ("tuning", "test"):
            path = self.committed / f"{split}.jsonl"
            rewrite(path, [{k: v for k, v in r.items() if k not in ("split", "side")} for r in rows if r["split"] == split])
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
        blind = [{k: v for k, v in e.items() if k not in ("verdict", "why", "split", "side")} for e in examples]
        said = {e["id"]: e["verdict"] == "pass" for e in examples}
        check = self.grade(command, blind, True, limit)
        split = {e["id"]: e["split"] for e in examples}
        run = {"label": label, "at": time.time(), "command": " ".join(command), "commit": self.commit(), "grader": {
            kind: {"agree": sum(r["passed"] == said[r["id"]] for r in rows), "total": len(rows)}
            for kind in ("pass", "fail") if (rows := [r for r in check if said[r["id"]] == (kind == "pass") and split[r["id"]] == "test"])
        }, "disagree": [r["id"] for r in check if r["passed"] != said[r["id"]]], "results": [], "tuning": {
            "agree": sum(r["passed"] == said[r["id"]] for r in check if split[r["id"]] == "tuning"),
            "total": sum(s == "tuning" for s in split.values())},
            "alike": similar_rows([frozenset(re.findall(r"\w+", e["input"].lower())) for e in test])}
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

    def view(self) -> dict:
        labels, examples, runs = self.labels(), self.examples(), lines(self.file("runs.jsonl"))
        first = {x["case"]: x["verdict"] for x in labels if x.get("verdict") and not x.get("repeat")}
        again = [x for x in labels if x.get("repeat")]
        cases = self.cases()
        pools = {c["id"]: c["pool"] for c in cases}
        judged = [{"passed": v == "pass"} for k, v in first.items() if v != "unsure" and pools.get(k) == "normal"]
        now, more = score(judged), len(judged) + 10
        wider = interval(round(now["passed"] / now["total"] * more), more) if judged else (0, 1)
        hints = {s["case"]: s["verdict"] for s in lines(self.file("suggested.jsonl"))}
        both = [k for k, v in first.items() if k in hints and v != "unsure" and hints[k] != "unsure"]
        texts = {e["id"]: {k: e[k] for k in ("input", "expected", "pool", "split")} for e in examples}
        return self.info | {
            "now": self.now(), "cases": len(cases), "judged": len(first), "good_rate": now,
            "gain": round((now["high"] - now["low"] - wider[1] + wider[0]) * 100, 1),
            "same": sum(first.get(x["case"]) == x["verdict"] for x in again), "again": len(again),
            "claude": {"agree": sum(first[k] == hints[k] for k in both), "total": len(both), "ready": len(hints)},
            "examples": {s: sum(e["split"] == s for e in examples) for s in ("tuning", "test")},
            "verdicts": {v: sum(e["verdict"] == v and e["split"] == "test" for e in examples) for v in ("pass", "fail")},
            "runs": [r | {"results": [x | texts[x["id"]] for x in r["results"] if not x["passed"] and x["id"] in texts],
                          "disagree": [texts[i] | {"id": i} for i in r["disagree"] if i in texts]} for r in runs[-1:]],
            "history": [{k: r.get(k) for k in ("label", "at", "commit", "scores")} for r in runs[-12:]],
            "approved": [{k: e.get(k) for k in ("id", *TEXTS, "expected", "verdict", "why", "split", "pool", "source", "approved")} for e in examples], "report": self.validate(),
            "removed": sum(x.get("changed") == "removed" for x in labels)}


def features(repo: Path) -> list[Feature]:
    folder = repo / ".repo-audit/cases"
    return [Feature(repo, p.parent.name) for p in sorted(folder.glob("*/feature.json"))]
