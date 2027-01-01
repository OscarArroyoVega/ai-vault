"""What a part of the plan asks of the person: why, what to do, where, and what depends on it.

A part that only says "check the list" leaves the person without a place to go and without a way to tell right
from wrong. So each part of theirs carries a guide, which the page draws with the steps and a diagram:

    {"task": "list", "why": "...", "from": ["20 pairs Claude chose"], "to": ["Test of the lookup", "Score"],
     "wrong": "what goes wrong later if this is wrong", "steps": ["...", "..."], "minutes": 10,
     "examples": [{"text": "...", "answer": "Right", "because": "..."}], "see": ["..."],
     "open": [{"label": "Open the app", "url": "http://127.0.0.1:5173"}], "expert": "a tax adviser", "good": "..."}
"""
import re

TASKS = {"label": "judge answers of an AI call", "list": "check a list row by row", "look": "look at something that was recorded or made",
         "other": "anything that is not about data, such as pushing a branch"}
DATA = ("label", "list", "look")  # the page gives these a colour of their own
URL = re.compile(r"https?://[\w.:\[\]-]+(/[^\s\"'<>]*)?")


def unclear(guide: dict | None, part: dict) -> list[str]:
    """What is missing before a person could follow this guide."""
    if not isinstance(guide, dict):
        return ["a part of the person needs a 'guide': why it matters, what to do step by step, and where"]
    out, task = [], guide.get("task")

    def text(value, most: int) -> bool:
        return isinstance(value, str) and bool(value.strip()) and len(value) <= most

    def texts(key: str, least: int, most: int, size: int, what: str) -> None:
        got = guide.get(key) or []
        if not isinstance(got, list) or not least <= len(got) <= most or not all(text(x, size) for x in got):
            out.append(f"guide: {key!r} is a list of {least} to {most} texts of at most {size} characters: {what}")

    if task not in TASKS:
        return [f"guide: 'task' is one of {', '.join(f'{k} ({v})' for k, v in TASKS.items())}"]
    if not text(guide.get("why"), 400):
        out.append("guide: lacks 'why' of at most 400 characters: what this is for")
    texts("steps", 1 if task == "other" else 2, 7, 240, "one action each, in order, with the name of the button or the place")
    if task in DATA:
        texts("from", 1, 3, 48, "where the data comes from, for the diagram")
        texts("to", 1, 3, 48, "what is built on it, for the diagram")
        if not text(guide.get("wrong"), 260):
            out.append("guide: lacks 'wrong' of at most 260 characters: what goes wrong later if this is wrong or skipped")
    if task in ("label", "list"):
        rows = guide.get("examples") or []
        if not isinstance(rows, list) or not 2 <= len(rows) <= 4 or not all(isinstance(r, dict) and text(r.get("text"), 400) and text(r.get("answer"), 30) and text(r.get("because"), 240) for r in rows):
            out.append("guide: 'examples' has 2 to 4 cases with text, answer and because, at least one right and one wrong")
        if not text(guide.get("expert"), 60):
            out.append("guide: 'expert' says who knows the subject and checks it again later, such as 'a tax adviser'")
    if task == "look":
        texts("see", 1, 6, 200, "what the person sees when it is right")
    if task == "label" and not part.get("feature"):
        out.append("guide: to judge answers, the substep needs the 'feature' they belong to")
    if guide.get("good") is not None and not text(guide["good"], 1200):
        out.append("guide: 'good' is a proposal of at most 1200 characters for what a good answer is")
    if guide.get("minutes") is not None and not (isinstance(guide["minutes"], int) and 1 <= guide["minutes"] <= 600):
        out.append("guide: 'minutes' is a whole number")
    places = guide.get("open") or []
    if not isinstance(places, list) or len(places) > 3 or not all(isinstance(p, dict) and text(p.get("label"), 50) and URL.fullmatch(str(p.get("url"))) for p in places):
        out.append("guide: 'open' has at most 3 places, each with a label and an address that begins with http")
    return out
