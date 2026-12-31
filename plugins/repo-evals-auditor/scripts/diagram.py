"""The diagrams that explain a plan: what it adds, and which part of the software each addition is about.

Claude writes the pieces and the links. The page draws them on the map of the software, and shows what is
finished and what is being built. This file checks that they fit the plan and the map.
"""
import re

from find_llm_calls import redact

ID = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
KINDS = {"record": "code that records the AI calls", "viewer": "where recorded calls are looked at", "test": "tests",
         "data": "examples and other data", "eval": "what gives a score", "other": "anything else, such as a document or a check on GitHub"}
MOST_PIECES, MOST_LINKS = 14, 36  # more cannot be read at once
LONGEST = {"name": 44, "about": 110, "what": 70}


def faults(diagram: dict | None, plan: dict, systems: list) -> list[str]:
    """What has to be corrected before the diagrams can be shown."""
    if not isinstance(diagram, dict) or not isinstance(diagram.get("pieces"), list) or not isinstance(diagram.get("links"), list):
        return ["diagram.json has a list of 'pieces', which the plan adds or uses, and a list of 'links' between them and the systems of the map"]
    if not all(isinstance(x, dict) for x in diagram["pieces"] + diagram["links"]):
        return ["each piece and each link of diagram.json is an object with its fields"]
    out, parts = [], {f"{s['id']}/{p['id']}": p for s in plan["steps"] for p in s["substeps"]}
    known, pieces, links = {s["id"] for s in systems}, diagram["pieces"], diagram["links"]

    def text(thing: dict, key: str) -> bool:
        return isinstance(thing.get(key), str) and bool(thing[key].strip()) and len(thing[key]) <= LONGEST[key]

    if len(pieces) > MOST_PIECES or len(links) > MOST_LINKS:
        out.append(f"at most {MOST_PIECES} pieces and {MOST_LINKS} links can be read; join pieces that belong together")
    ids = set()
    for piece in pieces:
        name = piece.get("id")
        if not ID.fullmatch(name or "") or name in ids | known:
            out.append(f"piece {name!r}: needs its own id of small letters, digits and hyphens, which is not the id of a system")
        ids.add(name)
        out += [f"piece {name}: lacks {k!r} of at most {LONGEST[k]} characters" for k in ("name", "about") if not text(piece, k)]
        if piece.get("kind") not in KINDS:
            out.append(f"piece {name}: 'kind' is one of {', '.join(KINDS)}")
        if piece.get("exists") is not True and piece.get("by") not in parts:
            out.append(f"piece {name}: 'by' is the substep that adds it, such as setup/tracing. If it is there already, say \"exists\": true")
        if piece.get("kind") != "other" and not any(name in (link.get("from"), link.get("to")) for link in links):
            out.append(f"piece {name}: no link says what it is connected to")
    for link in links:
        ends = (link.get("from"), link.get("to"))
        name = f"link {ends[0]} to {ends[1]}"
        out += [f"{name}: there is no system or piece {end!r}" for end in ends if end not in ids | known]
        if ends[0] == ends[1] or all(end in known for end in ends):
            out.append(f"{name}: a link joins a piece with a system or with another piece")
        if link.get("by") not in parts:
            out.append(f"{name}: 'by' is the substep that makes it, such as setup/tracing")
        if not text(link, "what"):
            out.append(f"{name}: lacks 'what' of at most {LONGEST['what']} characters: what goes along it, or what is tested")
    seen = {x.get("by") for x in pieces + links}
    out += [f"step {s['id']}: nothing in the diagrams belongs to it" for s in plan["steps"] if not any(str(by).split("/")[0] == s["id"] for by in seen)]
    # The person must see every part of the software that the plan touches.
    for path, part in parts.items():
        for file in part.get("app") or {}:
            for system in systems:
                if file in system["files"] and not any(link.get("by") == path and system["id"] in (link.get("from"), link.get("to")) for link in links):
                    out.append(f"{path}: it touches {file}, but no link of this substep goes to the system {system['id']!r}")
    if redact(str(diagram))[1]:
        out.append("the diagrams contain something that looks like a secret")
    return out
