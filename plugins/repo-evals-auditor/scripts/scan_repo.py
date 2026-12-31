#!/usr/bin/env python3
"""Inventory a repository for the audit: tests, model calls, evals, datasets, feedback, RL.

    scan_repo.py <repo> [--out scan.json]

Wide and cheap: it lists candidates for the specialists to read. It never runs
repository code, and prints labels and line numbers rather than code.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from find_llm_calls import CODE_EXT, MANIFESTS, PATTERNS, PRIMARY, code_only, walk

TEST_FILE = re.compile(r"(^|/)(test_[^/]+|[^/]+_test|[^/]+[.-](test|spec)|conftest|[^/]+Tests?)\.\w+$")
TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|specs?|e2e)/")
EVAL_PATH = re.compile(r"(^|/)(evals?|evaluations?|graders?|judges?|promptfoo[^/]*|benchmarks?)([/._-]|$)", re.I)
SAMPLE = 300  # rows compared per data file; comparison is quadratic
DATA_FILE = re.compile(r"\.(jsonl|ndjson|csv|tsv|parquet)$", re.I)
SIGNALS = {
    "feedback": re.compile(r"thumbs?_?(up|down)|\bfeedback\b|user_?rating|\bupvote|\bcorrected_\w+|regenerat", re.I),
    "rl_or_tuning": re.compile(
        r"\b(GRPO|PPO|DPO|KTO|ORPO|SFT|RFT|Reward)(Trainer|Config)\b|\breward_(funcs?|fn|model|function)\b|"
        r"\w*_reward\b|fine_tuning\.jobs|\b(GEPA|MIPROv2|BootstrapFewShot\w*)\b"),
    "tracing": re.compile(
        r"\b(langsmith|langfuse|phoenix|openinference|opentelemetry|logfire|weave|braintrust|mlflow)\b|"
        r"\btrace_?id\b|\brun_id\b", re.I),
    "llm_judge": re.compile(r"\bjudge\w*\b|\brate the\b|\bscore\b.{0,40}\b(1|0)\s*(to|-)\s*(5|10|100)\b", re.I),
    "money_or_access": re.compile(r"\b(refund|payment|charge|invoice|price|password|permission|authori[sz]e|delete)\w*", re.I),
}


def words(line: str) -> frozenset:
    return frozenset(re.findall(r"\w+", line.lower()))


def similar_rows(rows: list, others: list | None = None) -> int:
    """Count rows that share most of their words with another row (or with a row in `others`)."""
    count = 0
    for i, row in enumerate(rows):
        pool = others if others is not None else rows[:i] + rows[i + 1:]
        count += any(len(row & other) >= 0.7 * len(row | other) for other in pool)
    return count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--out")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"error: {repo} is not a folder", file=sys.stderr)
        return 2

    sources, tests, datasets, evals, manifests, ci = {}, {}, [], [], [], []
    samples = {}
    # Datasets are often larger than source files, so the size limit is generous.
    for path, rel in walk(str(repo), include_tests=True, max_bytes=20_000_000):
        if rel.startswith(".repo-audit/"):
            continue
        name, ext = rel.rsplit("/", 1)[-1], Path(rel).suffix.lower()
        if EVAL_PATH.search(rel):
            evals.append(rel)
        if DATA_FILE.search(rel):
            entry = {"path": rel}
            if ext != ".parquet":
                with open(path, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()
                entry["lines"] = len(lines)
                samples[rel] = [words(line) for line in lines[:SAMPLE]]
                entry["near_duplicates_in_sample"] = similar_rows(samples[rel])
            datasets.append(entry)
        elif name in MANIFESTS:
            manifests.append(rel)
        elif rel.startswith(".github/workflows/") or name in (".gitlab-ci.yml", "Jenkinsfile", ".pre-commit-config.yaml", "Makefile"):
            ci.append(rel)
        elif ext in CODE_EXT:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
            is_test = TEST_FILE.search(rel) or TEST_DIR.search(rel)
            (tests if is_test else sources)[rel] = text

    files = []
    for rel, text in sources.items():
        if not text.strip():
            continue
        stem = Path(rel).stem
        if stem in ("index", "__init__", "main", "mod"):  # too generic to match by name alone
            stem = f"{Path(rel).parent.name}/{stem}" if stem != "__init__" else Path(rel).parent.name
        mentioned = re.compile(rf"(?<![\w-]){re.escape(stem)}(?![\w-])")
        hits = {}
        lines = text.splitlines()
        code = code_only(lines, CODE_EXT[Path(rel).suffix.lower()])  # a call named in a comment is not a call
        for number, line in enumerate(lines, 1):
            if len(line) > 2000:  # minified or data
                continue
            for category, label, rx in PATTERNS:
                if category in (*PRIMARY, "tool_definition") and rx.search(code[number - 1] if category in PRIMARY else line):
                    hits.setdefault(category, []).append({"line": number, "label": label})
            for category, rx in SIGNALS.items():
                if rx.search(line):
                    hits.setdefault(category, []).append({"line": number})
        files.append({
            "path": rel,
            "lines": text.count("\n") + 1,
            "mentioned_in_tests": sorted(t for t, body in tests.items() if mentioned.search(body)),
            "signals": hits,
        })

    overlap = [
        {"file": a, "rows_similar_to": b, "count": n, "of": len(samples[a])}
        for a in samples for b in samples if a != b and (n := similar_rows(samples[a], samples[b]))
    ]
    result = {
        "dataset_overlap": overlap,
        "source_files": files, "test_files": sorted(tests), "eval_paths": evals,
        "datasets": datasets, "manifests": manifests, "ci": ci,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=1))

    print(f"{len(files)} source files, {len(tests)} test files, {len(datasets)} data files, {len(evals)} eval paths")
    print("CI, hooks and task files:", ", ".join(ci) or "none found")
    print("Data:", ", ".join(f"{d['path']} ({d.get('lines', '?')} lines, {d.get('near_duplicates_in_sample', '?')} near-duplicates)" for d in datasets) or "none found")
    for o in overlap:
        print(f"Overlap: {o['count']} of {o['of']} sampled rows in {o['file']} resemble a row in {o['rows_similar_to']}")
    print("Eval paths:", ", ".join(evals[:20]) or "none found")
    for category in (*PRIMARY, "tool_definition", *SIGNALS):
        where = [f"{f['path']}:{f['signals'][category][0]['line']}" for f in files if category in f["signals"]]
        if where:
            print(f"{category}: {', '.join(where[:15])}{' ...' if len(where) > 15 else ''}")
    bare = sorted((f for f in files if not f["mentioned_in_tests"] and not EVAL_PATH.search(f["path"])), key=lambda f: -f["lines"])
    print("Not mentioned in any test (largest first):", ", ".join(f["path"] for f in bare[:25]) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
