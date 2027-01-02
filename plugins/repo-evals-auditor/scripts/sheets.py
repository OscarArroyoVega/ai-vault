"""A list that Claude wrote and a person checks row by row, such as the expected results of a test.

Each list is one file, .repo-audit/lists/<id>.json, which git ignores. The data itself stays in the repository, in the file
that the list names. The person says for each row if it is right, wrong or not sure. What is wrong goes back to Claude, which
corrects the repository and shows the list again: unchanged rows keep their verdict, and changed ones are checked again.

Like a dataset, a list that an LLM wrote is marked as such, and stays an open task until a specialist checked it.
"""
import re
import time
from pathlib import Path

from cases import LINK, RANK, VERDICTS, Bad
from find_llm_calls import redact
from store import read, write

MOST = 200


class Sheet:
    def __init__(self, repo: Path, name: str):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", name or ""):
            raise Bad("the id of a list has only small letters, digits and hyphens")
        self.repo, self.id, self.path = repo, name, repo / ".repo-audit/lists" / f"{name}.json"

    @property
    def data(self) -> dict:
        if (data := read(self.path)) is None:
            raise Bad(f"there is no list {self.id!r}")
        return data

    def update(self, **changes) -> None:
        write(self.path, self.data | changes)

    # ---- Claude's side ---------------------------------------------------------

    def faults(self, got: dict) -> list[str]:
        out, seen = [], set()
        text = lambda x, most: isinstance(x, str) and bool(x.strip()) and len(x) <= most  # noqa: E731
        out += [f"the list lacks {k!r} of at most {most} characters" for k, most in (("title", 80), ("question", 160), ("file", 300)) if not text(got.get(k), most)]
        if text(got.get("file"), 300) and not ((path := (self.repo / got["file"]).resolve()).is_relative_to(self.repo) and path.is_file()):
            out.append(f"the list is about {got['file']}, which does not exist in the repository")
        rows = got.get("rows")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MOST or not all(isinstance(r, dict) for r in rows):
            return [*out, f"the list needs 1 to {MOST} 'rows'"]
        for row in rows:
            name = row.get("id")
            if not isinstance(name, str) or not re.fullmatch(r"[\w.-]{1,80}", name) or name in seen:
                out.append(f"row {name!r}: needs its own id of letters, digits, dots and hyphens")
            seen.add(name if isinstance(name, str) else "")
            if not text(row.get("title"), 140):
                out.append(f"row {name}: lacks a 'title' of at most 140 characters")
            show = row.get("show")
            if not isinstance(show, dict) or not 1 <= len(show) <= 6 or not all(text(k, 40) and text(v, 6000) for k, v in show.items()):
                out.append(f"row {name}: 'show' has 1 to 6 texts, each under a name that the person understands")
            if row.get("link") is not None and not LINK.fullmatch(str(row["link"])):
                out.append(f"row {name}: 'link' is the address of the source")
        if redact(str(got))[1]:
            out.append("the list contains something that looks like a secret")
        return out

    def show(self, got: dict, part: str) -> None:
        """Show a new list, or the corrected one. A verdict holds only for the text it was given on."""
        old = read(self.path) or {"rows": [], "marks": {}}
        before, marks = {r["id"]: r for r in old["rows"]}, {}
        same = lambda r: r["id"] in before and all(before[r["id"]].get(k) == r.get(k) for k in ("title", "show"))  # noqa: E731
        rows = [{k: r[k] for k in ("id", "title", "show", "link") if r.get(k)} for r in got["rows"]]
        if old.get("state") == "correcting" and (kept := [r["title"] for r in rows if same(r) and self.mark_of(old, r["id"]).get("verdict") == "fail"]):
            raise Bad(f"the person said that these rows are wrong, and they did not change: {'; '.join(kept)}. Correct them, take them out, or ask with 'stuck'")
        for row in rows:
            if same(row):
                marks[row["id"]] = old["marks"].get(row["id"], [])
                if before[row["id"]].get("was"):
                    row["was"] = before[row["id"]]["was"]
            elif row["id"] in before:
                row["was"] = before[row["id"]]["show"] | ({"You said": note} if (note := self.mark_of(old, row["id"]).get("note")) else {})
        write(self.path, {"id": self.id, "title": got["title"], "question": got["question"], "file": got["file"], "part": part, "rows": rows,
                          "marks": marks, "state": "ready", "draft": None, "since": time.time()})

    def draft(self, rows: list) -> int:
        """Claude's own check, a first version. It never replaces what a person said."""
        data, done = self.data, 0
        ids = {r["id"] for r in data["rows"]}
        if bad := [r.get("case") for r in rows if r.get("case") not in ids or r.get("verdict") not in VERDICTS or not r.get("reason")]:
            raise Bad(f"each line needs a known row, a verdict (pass, fail or unsure) and a reason; look at {bad[0]!r}")
        for r in rows:
            if not data["marks"].get(r["case"]):
                data["marks"][r["case"]] = [{"verdict": r["verdict"], "note": str(r["reason"])[:1000], "by": "claude", "at": time.time()}]
                done += 1
        write(self.path, data | {"draft": None})
        return done

    def wrong(self) -> list[dict]:
        data = self.data
        return [{"id": r["id"], "title": r["title"], "show": r["show"], "what the person said": m["note"]} for r in data["rows"] if (m := self.mark_of(data, r["id"])).get("verdict") == "fail"]

    # ---- the person's side --------------------------------------------------------

    @staticmethod
    def mark_of(data: dict, row: str) -> dict:
        return (data["marks"].get(row) or [{}])[-1]

    def record(self, act: str, body: dict, note: str, by: str) -> None:
        data = self.data
        if data["state"] != "ready":
            raise Bad("Claude is correcting this list. Wait for it")
        if act == "mark":
            row, verdict = body.get("row"), body.get("verdict")
            if row not in {r["id"] for r in data["rows"]} or verdict not in VERDICTS:
                raise Bad("there is no such row, or no such verdict")
            if verdict == "fail" and not note:
                raise Bad("say what is wrong with this row, or what it should say")
            data["marks"].setdefault(row, []).append({"verdict": verdict, "note": note, "by": by, "at": time.time()})
            if all(data["marks"].get(r["id"]) for r in data["rows"]):
                data["draft"] = None  # the person was faster
            write(self.path, data)
        elif act == "correct":
            if not self.wrong():
                raise Bad("no row is marked as wrong")
            self.update(state="correcting", since=time.time())
        elif act == "draft":
            if all(data["marks"].get(r["id"]) for r in data["rows"]):
                raise Bad("every row has a verdict already")
            self.update(draft=time.time())
        else:
            raise Bad("this is not possible now")

    def levels(self) -> dict:
        data = self.data
        by = [self.mark_of(data, r["id"]).get("by") for r in data["rows"]]
        return {k: by.count(k) for k in RANK}

    def measure(self) -> tuple[bool, str]:
        """Done when every row has a verdict and none is wrong. What nobody could tell waits for the specialist."""
        view = self.view()
        count = view["count"]
        value = f"{count['pass']} of {len(view['rows'])}" + (f", {count['unsure']} not sure" if count["unsure"] else "") + (f", {count['fail']} to correct" if count["fail"] else "")
        return not count["open"] and not count["fail"], value

    def view(self) -> dict:
        data = self.data
        rows = [r | {"mark": self.mark_of(data, r["id"]) or None} for r in data["rows"]]
        said = [(r["mark"] or {}).get("verdict", "open") for r in rows]
        return {k: data[k] for k in ("id", "title", "question", "file", "part", "state", "draft", "since")} | {
            "rows": rows, "levels": self.levels(), "count": {k: said.count(k) for k in (*VERDICTS, "open")}}


def sheets(repo: Path) -> list[Sheet]:
    return [s for p in sorted((repo / ".repo-audit/lists").glob("*.json")) if not (s := Sheet(repo, p.stem)).data.get("aside")]
