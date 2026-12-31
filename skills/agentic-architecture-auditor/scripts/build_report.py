#!/usr/bin/env python3
"""Validate report data and build the self-contained HTML report.

Usage:
    python build_report.py <report-data.json> --out <report.html>
                           [--repo <repo-root>] [--scan <scan.json>] [--strict]

What it checks (errors stop the build; warnings are printed):
  * required fields, unique ids, allowed node types / edge styles
  * every diagram edge points at nodes that exist
  * diagram nodes and components line up (a box you can click has details)
  * every component and issue cites evidence
  * guarantees and high-severity issues quote the code and say how they were challenged
  * with --repo: every cited file exists, cited line numbers are in range, and
    every quote is really at the lines cited. This is the guard against invented
    components and claims, so pass --repo whenever the repository is on disk.
  * with --scan: every candidate call the scanner found is explained in `call_sites`
  * a box marked "changed" in a proposal does not keep its old description
  * nothing that looks like a secret value ends up in the report

--strict turns warnings into errors.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

NODE_TYPES = {
    "entry", "output", "human", "system", "agent", "subagent", "llm", "router",
    "tool", "mcp", "prompt", "code", "service", "guardrail", "datastore",
    "vector_store", "memory", "queue", "api",
}
EDGE_STYLES = {"sync", "async", "parallel", "conditional", "data"}
KINDS = {"single_call", "workflow", "agent", "multi_agent"}
VERDICTS = {"keep", "simplify", "restructure", "extend"}
CONFIDENCE = {"verified", "inferred", "unknown"}
STATUS = {"added", "removed", "changed", "unchanged"}
DIRECTIONS = {"better", "worse", "neutral", "unknown"}
SEVERITY = {"high", "medium", "low"}
GUARANTEE = {"holds", "conditional", "broken"}
NO_TEST = "none found"
QUOTE_SLACK = 3     # lines around the cited ones in which a quote may sit
QUOTE_CHARS = (6, 160)

# Length limits. The report is read by busy people: the diagrams carry the structure and the
# text explains only what a diagram cannot. Going over a limit fails the build.
WORDS = {
    "summary": 60, "global.description": 30,
    "system.one_liner": 15, "system.purpose": 60,
    "io.description": 12, "note.summary": 15, "note.body": 70,
    "component.summary": 15, "component.details": 70,
    "issue.title": 8, "issue.detail": 40, "minor": 20, "challenge": 30,
    "guarantee.claim": 20, "guarantee.enforced_by": 20, "guarantee.breaks_when": 30, "call.skip": 12,
    "proposal.title": 10, "proposal.summary": 40, "pro_con": 15, "validate": 30,
    "cross.title": 10, "cross.detail": 50, "open_question": 25, "limitation": 25,
    "wrap.found": 60, "wrap.top": 70, "wrap.label": 4, "wrap.also": 25, "wrap.not_verified": 10,
}
COUNTS = {
    "io": 4, "notes": 4, "issues": 3, "minor": 5, "guarantees": 3, "pros": 3, "cons": 3,
    "cross_cutting": 4, "open_questions": 5, "limitations": 4,
    "wrap.top": 3, "wrap.also": 4, "wrap.not_verified": 8,
}
NOT_SHOWN = {  # older fields the short report no longer renders
    "system": ("connections", "flow"), "proposal": ("changes", "impact"), "evaluation": ("strengths",),
}


def squash(text) -> str:
    return " ".join(str(text or "").split())


def n_words(text) -> int:
    if isinstance(text, list):
        return sum(n_words(t) for t in text)
    return len(str(text or "").replace("`", " ").split())


SECRET_PATTERNS = [
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


class Checker:
    def __init__(self, repo: str | None):
        self.repo = os.path.abspath(repo) if repo else None
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self._files: dict[str, list[str] | None] = {}

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    # -- evidence ---------------------------------------------------------
    def _read(self, rel: str) -> list[str] | None:
        if rel not in self._files:
            path = os.path.normpath(os.path.join(self.repo, rel))
            if not path.startswith(self.repo + os.sep) or not os.path.isfile(path):
                self._files[rel] = None
            else:
                with open(path, "rb") as fh:
                    self._files[rel] = [ln.decode("utf-8", "replace") for ln in fh.read().splitlines()]
        return self._files[rel]

    def _lines_in(self, rel: str) -> int | None:
        lines = self._read(rel)
        return None if lines is None else len(lines)

    def quote(self, ev: dict, nums: list[int], where: str) -> None:
        """The quoted code must be at the cited lines; spacing and line breaks do not matter."""
        quote = squash(ev["quote"])
        low, high = QUOTE_CHARS
        if not low <= len(quote) <= high:
            self.err(f"{where}: the quote for {ev['file']} has {len(quote)} characters; use {low} to {high}, copied from the code")
            return
        if not nums:
            self.err(f"{where}: a quote needs 'lines' ({ev['file']})")
            return
        if not self.repo:
            return
        lines = self._read(ev["file"]) or []
        if ev["file"].endswith(".ipynb"):  # cells are stored as JSON strings, so look in the whole notebook
            try:
                cells = json.loads("\n".join(lines)).get("cells", [])
                near = " ".join("".join(c.get("source", [])) for c in cells)
            except (ValueError, AttributeError):
                near = " ".join(lines)
        else:
            near = " ".join(lines[max(0, min(nums) - 1 - QUOTE_SLACK): max(nums) + QUOTE_SLACK])
        if quote not in squash(near):
            self.err(f"{where}: quote not found at {ev['file']}:{ev['lines']}: {quote[:80]!r}. Copy it from the code, or correct the claim")

    def evidence(self, items, where: str, required: bool = False, quoted: bool = False) -> None:
        if items is None:
            items = []
        if not isinstance(items, list):
            items = [items]
        if required and not items:
            self.warn(f"{where}: no evidence cited (add file and lines, or lower its confidence)")
        if quoted and not any(isinstance(ev, dict) and str(ev.get("quote") or "").strip() for ev in items):
            self.err(f"{where}: needs evidence with a 'quote' copied from the code (leave out any secret value)")
        for ev in items:
            if isinstance(ev, str):
                m = re.match(r"^(.*?)(?::(\d+(?:-\d+)?))?$", ev)
                ev = {"file": m.group(1), "lines": m.group(2)}
            if not isinstance(ev, dict) or not ev.get("file"):
                self.err(f"{where}: evidence entry needs a 'file' ({ev!r})")
                continue
            lines = ev.get("lines")
            nums = [int(x) for x in re.findall(r"\d+", str(lines or ""))]
            if self.repo:
                total = self._lines_in(ev["file"])
                if total is None:
                    self.err(f"{where}: cited file does not exist in the repo: {ev['file']}")
                    continue
                if lines not in (None, ""):
                    if not nums:
                        self.err(f"{where}: cannot read line reference {lines!r} for {ev['file']}")
                        continue
                    if max(nums) > total or min(nums) < 1:
                        self.err(f"{where}: {ev['file']}:{lines} is out of range (file has {total} lines)")
                        continue
            if ev.get("quote"):
                self.quote(ev, nums, where)

    # -- diagrams ---------------------------------------------------------
    def loop(self, n: dict, where: str, required: bool) -> None:
        """Agents repeat; the report must show what ends the loop and the step limit."""
        L = n.get("loop")
        nid = n.get("id")
        if L is None:
            if required:
                self.err(f"{where}: {n.get('type')} node '{nid}' needs \"loop\": {{\"until\": \"what ends it\", "
                         f"\"max\": \"the step limit, or 'none'\"}} so the diagram shows the loop")
            return
        if isinstance(L, str):
            L = {"until": L}
        if not isinstance(L, dict) or not str(L.get("until", "")).strip():
            self.err(f"{where}: node '{nid}' loop needs 'until' (what makes it stop)")
            return
        if "max" not in L:
            self.err(f"{where}: node '{nid}' loop needs 'max': the step/retry limit found in the code, or 'none' if there is none")
        if L.get("status") and L["status"] not in STATUS:
            self.err(f"{where}: node '{nid}' loop status must be one of {sorted(STATUS)}")
        if len(str(L.get("until", ""))) > 48:
            self.warn(f"{where}: node '{nid}' loop 'until' is long and will be cut; keep it to a few words")

    def diagram(self, d, where: str, proposal: bool = False, global_view: bool = False) -> set[str]:
        if not isinstance(d, dict) or not d.get("nodes"):
            self.err(f"{where}: diagram needs a non-empty 'nodes' list")
            return set()
        ids: set[str] = set()
        for n in d["nodes"]:
            nid = n.get("id")
            if not nid:
                self.err(f"{where}: a node has no id")
                continue
            if nid in ids:
                self.err(f"{where}: duplicate node id '{nid}'")
            ids.add(nid)
            if not n.get("label"):
                self.err(f"{where}: node '{nid}' has no label")
            if n.get("type") not in NODE_TYPES:
                self.err(f"{where}: node '{nid}' has unknown type {n.get('type')!r}; use one of {sorted(NODE_TYPES)}")
            if n.get("status") and n["status"] not in STATUS:
                self.err(f"{where}: node '{nid}' status must be one of {sorted(STATUS)}")
            needs_loop = (not global_view and n.get("type") in ("agent", "subagent")
                          and n.get("status") != "removed")
            self.loop(n, where, needs_loop)
            if len(n.get("label", "")) > 60:
                self.warn(f"{where}: node '{nid}' label is long and will be cut; keep labels under ~45 characters")
        linked: set[str] = set()
        for e in d.get("edges", []):
            for end in ("from", "to"):
                if e.get(end) not in ids:
                    self.err(f"{where}: edge {e.get('from')!r} -> {e.get('to')!r} points at a node that is not in this diagram")
                else:
                    linked.add(e[end])
            if e.get("style") and e["style"] not in EDGE_STYLES:
                self.err(f"{where}: edge style {e['style']!r} must be one of {sorted(EDGE_STYLES)}")
            if e.get("status") and e["status"] not in STATUS:
                self.err(f"{where}: edge status must be one of {sorted(STATUS)}")
            if len(e.get("label", "")) > 32:
                self.warn(f"{where}: edge label '{e['label']}' is long; keep to a few words")
        for nid in sorted(ids - linked):
            if len(ids) > 1:
                self.warn(f"{where}: node '{nid}' is not connected to anything")
        if len(ids) > 22:
            self.warn(f"{where}: {len(ids)} nodes is hard to read; group similar nodes (e.g. '9 CRUD tools') and list them in the expander")
        # crude width check: many nodes fed by the same parent end up in one very wide row
        fan: dict[str, int] = {}
        for e in d.get("edges", []):
            fan[e.get("from")] = fan.get(e.get("from"), 0) + 1
        for src, k in fan.items():
            if k > 7:
                self.warn(f"{where}: '{src}' fans out to {k} nodes, which makes a very wide row; group some of them")
        if proposal and not any(n.get("status") in ("added", "removed", "changed") for n in d["nodes"]) \
                and not any(e.get("status") in ("added", "removed", "changed") for e in d.get("edges", [])):
            self.warn(f"{where}: proposed diagram marks nothing as added/removed/changed, so the difference is invisible")
        return ids

    def stale_text(self, current, proposed, where: str) -> None:
        """A changed box that keeps its old description may still describe what the proposal removes."""
        before = {n.get("id"): n for n in (current or {}).get("nodes", [])}
        for n in (proposed or {}).get("nodes", []):
            old = before.get(n.get("id"), {}).get("summary")
            if n.get("status") == "changed" and old and squash(n.get("summary")) == squash(old):
                self.warn(f"{where}: node '{n.get('id')}' is marked changed but keeps its old summary {old!r}; "
                          "check that it still describes the proposed design")

    # -- claims -------------------------------------------------------------
    def guarantee(self, g, where: str) -> None:
        if not isinstance(g, dict) or not g.get("claim"):
            self.err(f"{where}: a guarantee needs a 'claim': what must always or never happen")
            return
        w = f"{where} guarantee '{g['claim']}'"
        if g.get("status") not in GUARANTEE:
            self.err(f"{w}: status must be one of {sorted(GUARANTEE)}")
        for field, hint in (("enforced_by", "the code that makes it true, or 'nothing'"),
                            ("breaks_when", "the case that breaks it, or what you tried and found nothing")):
            if not g.get(field):
                self.err(f"{w}: needs '{field}': {hint}")
            self.words(g.get(field), f"guarantee.{field}", f"{w} {field}")
        self.words(g["claim"], "guarantee.claim", f"{w} claim")
        self.evidence(g.get("evidence"), w, quoted=True)
        test = g.get("test")
        if not test or (isinstance(test, str) and test != NO_TEST):
            self.err(f"{w}: 'test' must cite the test that checks this claim ({{\"file\", \"lines\"}}), or be \"{NO_TEST}\"")
        elif test != NO_TEST:
            self.evidence(test, f"{w} test")

    def call_sites(self, data: dict, sys_ids: set, scan: dict | None) -> None:
        """Every candidate call is either tied to a system or skipped with a reason."""
        sites = data.get("call_sites")
        if sites is None:
            if scan is None and data.get("systems"):
                self.warn("no 'call_sites': the report cannot show a checked count of model calls")
            sites = []
        if not isinstance(sites, list):
            self.err("'call_sites' must be a list")
            return
        explained = set()
        for c in sites:
            if not isinstance(c, dict) or not c.get("file") or not isinstance(c.get("line"), int):
                self.err(f"call_sites: each entry needs 'file' and a 'line' number ({c!r})")
                continue
            w = f"call_sites {c['file']}:{c['line']}"
            if (c["file"], c["line"]) in explained:
                self.err(f"{w}: listed twice, so it would be counted twice")
            explained.add((c["file"], c["line"]))
            if bool(c.get("system")) == bool(c.get("skip")):
                self.err(f"{w}: give either 'system' (a real call) or 'skip' (the reason it is not counted)")
            refs = c.get("system") or []
            for ref in refs if isinstance(refs, list) else [refs]:
                if ref not in sys_ids:
                    self.err(f"{w}: unknown system '{ref}'")
            self.words(c.get("skip"), "call.skip", f"{w} skip")
            self.evidence({"file": c["file"], "lines": c["line"]}, w)
        if scan is not None:
            found = {(c["file"], c["line"]): c.get("label", "") for c in scan.get("call_sites", [])}
            for (file, line), label in sorted(found.items()):
                if (file, line) not in explained:
                    self.err(f"call_sites: the scanner found {file}:{line} [{label}] and the report does not explain it; "
                             "add it with its 'system', or with 'skip' and a reason")

    # -- whole document -----------------------------------------------------
    def words(self, text, key: str, where: str) -> None:
        n, limit = n_words(text), WORDS[key]
        if n > limit:
            self.err(f"{where}: {n} words, limit {limit}. Shorten it; keep only what the diagram does not already show")

    def count(self, items, key: str, where: str, hint: str = "") -> list:
        items = items or []
        if not isinstance(items, list):
            items = [items]
        if len(items) > COUNTS[key]:
            self.err(f"{where}: {len(items)} items, limit {COUNTS[key]}{hint}")
        return items

    def brevity(self, data: dict) -> None:
        meta = data.get("meta") or {}
        self.words(data.get("summary"), "summary", "summary")
        self.words((data.get("global") or {}).get("description"), "global.description", "global.description")
        for s in data.get("systems") or []:
            w = f"system '{s.get('id')}'"
            if not s.get("one_liner"):
                self.err(f"{w}: 'one_liner' is required; it is the line readers see first")
            self.words(s.get("one_liner"), "system.one_liner", f"{w} one_liner")
            self.words(s.get("purpose"), "system.purpose", f"{w} purpose")
            for field in ("inputs", "outputs"):
                for i in self.count(s.get(field), "io", f"{w} {field}", "; merge similar ones"):
                    if isinstance(i, dict):
                        self.words(i.get("description"), "io.description", f"{w} {field} '{i.get('name')}'")
            for n in self.count(s.get("notes"), "notes", f"{w} notes", "; keep the topics that matter"):
                self.words(n.get("summary"), "note.summary", f"{w} note '{n.get('title')}' summary")
                self.words(n.get("body"), "note.body", f"{w} note '{n.get('title')}' body")
            for c in s.get("components") or []:
                self.words(c.get("summary"), "component.summary", f"{w} component '{c.get('id')}' summary")
                self.words(c.get("details"), "component.details", f"{w} component '{c.get('id')}' details")
            ev = s.get("evaluation") or {}
            for i in self.count(ev.get("issues"), "issues", f"{w} issues", "; keep the 3 most severe and move the rest to evaluation.minor as one line each"):
                self.words(i.get("title"), "issue.title", f"{w} issue '{i.get('title')}' title")
                self.words(i.get("detail"), "issue.detail", f"{w} issue '{i.get('title')}' detail")
                self.words(i.get("challenge"), "challenge", f"{w} issue '{i.get('title')}' challenge")
            for m in self.count(ev.get("minor"), "minor", f"{w} minor issues", "; drop the least important"):
                self.words(m, "minor", f"{w} minor issue")
            self.count(ev.get("guarantees"), "guarantees", f"{w} guarantees", "; keep the ones whose failure costs most")
            for field in NOT_SHOWN["evaluation"]:
                if ev.get(field):
                    self.warn(f"{w}: '{field}' is no longer shown; state what must hold as 'guarantees', with evidence")
            p = s.get("proposal") or {}
            self.words(p.get("title"), "proposal.title", f"{w} proposal title")
            self.words(p.get("summary"), "proposal.summary", f"{w} proposal summary")
            for key in ("pros", "cons"):
                for t in self.count(p.get(key), key, f"{w} proposal {key}"):
                    self.words(t, "pro_con", f"{w} proposal {key[:-1]}")
            self.words(p.get("validate"), "validate", f"{w} proposal validate")
            for field in NOT_SHOWN["system"]:
                if s.get(field):
                    self.warn(f"{w}: '{field}' is no longer shown in the report; the diagram covers it, so drop it")
            for field in NOT_SHOWN["proposal"]:
                if p.get(field):
                    self.warn(f"{w} proposal: '{field}' is no longer shown; the proposed diagram and pros/cons cover it, so drop it")
        for c in self.count(data.get("cross_cutting"), "cross_cutting", "cross_cutting"):
            self.words(c.get("title"), "cross.title", f"cross_cutting '{c.get('title')}' title")
            self.words(c.get("detail"), "cross.detail", f"cross_cutting '{c.get('title')}' detail")
        for q in self.count(data.get("open_questions"), "open_questions", "open_questions"):
            self.words(q if isinstance(q, str) else q.get("question"), "open_question", "open question")
        for t in self.count(meta.get("limitations"), "limitations", "meta.limitations"):
            self.words(t, "limitation", "limitation")
        wu = data.get("wrap_up")
        if isinstance(wu, dict):
            self.words(wu.get("found"), "wrap.found", "wrap_up.found")
            for i, t in enumerate(self.count(wu.get("top"), "wrap.top", "wrap_up.top", "; keep the most important and move the rest to 'also'")):
                self.words(t.get("text"), "wrap.top", f"wrap_up.top[{i}] text")
                self.words(t.get("label"), "wrap.label", f"wrap_up.top[{i}] label")
            for t in self.count(wu.get("also"), "wrap.also", "wrap_up.also"):
                self.words(t, "wrap.also", "wrap_up.also item")
            for t in self.count(wu.get("not_verified"), "wrap.not_verified", "wrap_up.not_verified", "; group related items"):
                self.words(t, "wrap.not_verified", "wrap_up.not_verified item (a short phrase)")

    def check(self, data: dict, scan: dict | None = None) -> None:
        if not isinstance(data, dict):
            self.err("top level must be a JSON object")
            return
        meta = data.get("meta") or {}
        if not meta.get("repo"):
            self.err("meta.repo is required")
        if not data.get("summary"):
            self.warn("summary is empty")
        systems = data.get("systems")
        if not isinstance(systems, list):
            self.err("'systems' must be a list (it may be empty if the repo has no LLM code)")
            systems = []
        sys_ids = set()
        for s in systems:
            sid = s.get("id")
            if not sid:
                self.err("a system has no id")
                continue
            if sid in sys_ids:
                self.err(f"duplicate system id '{sid}'")
            sys_ids.add(sid)
        self.call_sites(data, sys_ids, scan)

        g = data.get("global")
        if systems or g:
            gids = self.diagram(g, "global diagram", global_view=True)
            shown = {n.get("system") for n in (g or {}).get("nodes", []) if n.get("system")}
            for ref in sorted(shown - sys_ids):
                self.err(f"global diagram: node links to system '{ref}', which is not in 'systems'")
            for sid in sorted(sys_ids - shown):
                self.err(f"global diagram: system '{sid}' is missing; add a node with \"system\": \"{sid}\"")
            del gids

        for s in systems:
            sid = s.get("id") or "?"
            w = f"system '{sid}'"
            for field in ("name", "purpose"):
                if not s.get(field):
                    self.err(f"{w}: '{field}' is required")
            if s.get("kind") not in KINDS:
                self.err(f"{w}: kind must be one of {sorted(KINDS)}")
            for field in ("inputs", "outputs"):
                if not s.get(field):
                    self.warn(f"{w}: no {field} listed")
            loc = s.get("location") or {}
            if not loc.get("entry_points"):
                self.warn(f"{w}: no entry points listed; where does execution start?")
            self.evidence(loc.get("entry_points"), f"{w} entry point")
            if self.repo:
                for f in loc.get("files", []) or []:
                    if self._lines_in(f) is None:
                        self.err(f"{w}: location.files lists a file that does not exist: {f}")
            for m in s.get("models", []) or []:
                if m.get("evidence"):
                    self.evidence(m["evidence"], f"{w} model '{m.get('name')}'")
            for i, n in enumerate(s.get("notes", []) or []):
                self.evidence(n.get("evidence"), f"{w} note {i + 1}")

            comps = s.get("components") or []
            if not comps:
                self.err(f"{w}: needs at least one component")
            comp_ids = set()
            for c in comps:
                cid = c.get("id")
                cw = f"{w} component '{cid}'"
                if not cid:
                    self.err(f"{w}: a component has no id")
                    continue
                if cid in comp_ids:
                    self.err(f"{w}: duplicate component id '{cid}'")
                comp_ids.add(cid)
                if not c.get("name"):
                    self.err(f"{cw}: 'name' is required")
                if c.get("type") not in NODE_TYPES:
                    self.err(f"{cw}: unknown type {c.get('type')!r}")
                if not c.get("summary"):
                    self.warn(f"{cw}: no one-line summary")
                if not c.get("details"):
                    self.warn(f"{cw}: no details; the expander will be empty")
                conf = c.get("confidence")
                if conf not in CONFIDENCE:
                    self.err(f"{cw}: confidence must be one of {sorted(CONFIDENCE)}")
                self.evidence(c.get("evidence"), cw, required=(conf == "verified"))
                if conf == "verified" and not c.get("evidence"):
                    self.err(f"{cw}: marked 'verified' without evidence; cite the code or mark it 'inferred'")

            node_ids = self.diagram(s.get("diagram"), f"{w} diagram")
            dia_types = {n.get("type") for n in (s.get("diagram") or {}).get("nodes", [])}
            if s.get("kind") in ("agent", "multi_agent") and not dia_types & {"agent", "subagent"}:
                self.err(f"{w}: kind is '{s.get('kind')}' but the diagram has no agent or subagent node, so its loop is not shown")
            covered = set()
            for n in (s.get("diagram") or {}).get("nodes", []):
                target = n.get("component") or n.get("id")
                if n.get("component") and n["component"] not in comp_ids:
                    self.err(f"{w} diagram: node '{n.get('id')}' links to component '{n['component']}', which does not exist")
                if target in comp_ids:
                    covered.add(target)
                elif n.get("type") not in ("entry", "output", "human"):
                    self.warn(f"{w} diagram: node '{n.get('id')}' has no matching component, so clicking it shows nothing")
            for cid in sorted(comp_ids - covered):
                self.warn(f"{w}: component '{cid}' does not appear in the diagram")
            del node_ids

            ev = s.get("evaluation") or {}
            for i in ev.get("issues", []) or []:
                iw = f"{w} issue '{i.get('title')}'"
                if i.get("severity") not in SEVERITY:
                    self.err(f"{iw}: severity must be one of {sorted(SEVERITY)}")
                high = i.get("severity") == "high"
                self.evidence(i.get("evidence"), iw, required=True, quoted=high)
                if high and not i.get("challenge"):
                    self.err(f"{iw}: high severity needs 'challenge': what you checked to prove it wrong, and what you found")
            guarantees = ev.get("guarantees") or []
            if not guarantees:
                self.warn(f"{w}: no guarantees listed; say what this system must always or never do, and whether it does")
            for g_ in guarantees if isinstance(guarantees, list) else [guarantees]:
                self.guarantee(g_, w)

            p = s.get("proposal")
            if not isinstance(p, dict):
                self.err(f"{w}: 'proposal' is required (use verdict 'keep' when the design is already right)")
                continue
            if p.get("verdict") not in VERDICTS:
                self.err(f"{w} proposal: verdict must be one of {sorted(VERDICTS)}")
            if not p.get("summary"):
                self.err(f"{w} proposal: 'summary' is required")
            if p.get("verdict") != "keep":
                if not p.get("pros") or not p.get("cons"):
                    self.err(f"{w} proposal: both 'pros' and 'cons' are required; every change has a cost")
                self.diagram(p.get("diagram"), f"{w} proposed diagram", proposal=True)
                self.stale_text(s.get("diagram"), p.get("diagram"), f"{w} proposed diagram")
                if not p.get("priority") or not p.get("effort"):
                    self.warn(f"{w} proposal: set 'priority' and 'effort'")
            elif p.get("diagram"):
                self.diagram(p["diagram"], f"{w} proposed diagram")

        wu = data.get("wrap_up")
        if systems and not isinstance(wu, dict):
            self.err("'wrap_up' is required: the closing summary (what it found, top findings, also flagged, not verified)")
        elif isinstance(wu, dict):
            if not wu.get("found"):
                self.err("wrap_up.found is required")
            if systems and not wu.get("top"):
                self.err("wrap_up.top needs at least one finding")
            if not wu.get("not_verified"):
                self.warn("wrap_up.not_verified is empty; say what static analysis could not confirm")
            for i, t in enumerate(wu.get("top") or []):
                if not isinstance(t, dict) or not t.get("text"):
                    self.err(f"wrap_up.top[{i}] needs 'text'")
                    continue
                if t.get("severity") not in SEVERITY:
                    self.err(f"wrap_up.top[{i}] severity must be one of {sorted(SEVERITY)}")
                if t.get("system") and t["system"] not in sys_ids:
                    self.err(f"wrap_up.top[{i}]: unknown system '{t['system']}'")
            if wu.get("not_verified") and (data.get("meta") or {}).get("limitations"):
                self.warn("meta.limitations is not shown when wrap_up.not_verified is set; merge it into not_verified")

        for c in data.get("cross_cutting", []) or []:
            for ref in c.get("systems", []) or []:
                if ref not in sys_ids:
                    self.err(f"cross_cutting '{c.get('title')}': unknown system '{ref}'")

        self.brevity(data)

        blob = json.dumps(data)
        for pat in SECRET_PATTERNS:
            m = pat.search(blob)
            if m:
                self.err(f"the report data contains what looks like a secret ({m.group(0)[:6]}...). Remove the value and cite its location instead")


def embed(template: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Keep the JSON inert inside <script>: no closing tags, comments or line separators.
    payload = (payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
               .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    if "__REPORT_DATA__" not in template:
        raise SystemExit("error: template is missing the __REPORT_DATA__ placeholder")
    return template.replace("__REPORT_DATA__", payload, 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", help="report-data.json")
    ap.add_argument("--out", required=True, help="path of the HTML file to write")
    ap.add_argument("--repo", help="repository root, to verify cited files and line numbers")
    ap.add_argument("--scan", help="scan.json from find_llm_calls.py, to check that every candidate call is explained")
    ap.add_argument("--template", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "report_template.html"))
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = ap.parse_args()

    try:
        with open(args.data, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except ValueError as exc:
        print(f"error: {args.data} is not valid JSON: {exc}", file=sys.stderr)
        return 2

    scan = None
    if args.scan:
        try:
            with open(args.scan, "r", encoding="utf-8") as fh:
                scan = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"error: cannot read {args.scan}: {exc}", file=sys.stderr)
            return 2
        if not isinstance(scan, dict) or "call_sites" not in scan:
            print(f"error: {args.scan} has no 'call_sites'; run this version of find_llm_calls.py again", file=sys.stderr)
            return 2

    ck = Checker(args.repo)
    ck.check(data, scan)
    for wmsg in ck.warnings:
        print(f"warning: {wmsg}")
    for emsg in ck.errors:
        print(f"ERROR: {emsg}")
    if not args.repo:
        print("note: --repo not given, so cited files, line numbers and quotes were not verified")
    if scan is None and data.get("systems"):
        print("note: --scan not given, so the scanner's candidates were not compared with call_sites")
    if ck.errors or (args.strict and ck.warnings):
        print(f"\nNot built: {len(ck.errors)} error(s), {len(ck.warnings)} warning(s). Fix the data and run again.")
        return 1

    with open(args.template, "r", encoding="utf-8") as fh:
        template = fh.read()
    html = embed(template, data)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(html)
    n_sys = len(data.get("systems", []))
    n_comp = sum(len(s.get("components", [])) for s in data.get("systems", []))
    print(f"\nBuilt {args.out} ({len(html) // 1024} KB): {n_sys} system(s), {n_comp} component(s), {len(ck.warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
