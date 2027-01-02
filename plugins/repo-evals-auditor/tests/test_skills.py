"""The skills are instructions, so what they name has to exist: files, commands and jobs."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from plan import Plan  # noqa: E402

DOCS = sorted([*ROOT.glob("skills/**/*.md"), *ROOT.glob("agents/*.md"), ROOT / "README.md"])
SCRIPTS = {name: (ROOT / f"scripts/{name}.py").read_text(encoding="utf-8") for name in ("guide", "implement", "plan")}


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_links_and_commands_exist(path):
    text = path.read_text(encoding="utf-8")
    for link in re.findall(r"\]\((?!https?:)([^)#\s]+)", text):
        assert (path.parent / link).exists(), link
    for script, command in re.findall(r"`<(guide|implement)> ([a-z]+)", text):
        assert re.search(rf"^    {script}\.py {command}\b", SCRIPTS[script], re.M), f"{script}.py {command}"
    for skill in re.findall(r"/?repo-evals-auditor:([a-z-]+)", text):
        assert (ROOT / f"skills/{skill}/SKILL.md").is_file() or (ROOT / f"agents/{skill}.md").is_file(), skill


def test_every_job_is_explained():
    done = set(re.findall(r'"do": "([a-z-]+)"', SCRIPTS["guide"] + SCRIPTS["plan"])) - {"nothing"}
    skills = {name: (ROOT / f"skills/{name}/SKILL.md").read_text(encoding="utf-8") for name in ("implement", "annotate")}
    assert {"collect", "generate", "correct-rows"} <= done
    assert [job for job in done - {"finish"} if f"`{job}`" not in skills["implement"]] == []
    assert [job for job in ("collect", "generate", "suggest", "draft", "correct-rows", "evaluate") if f"`{job}`" not in skills["annotate"]] == []


def test_the_example_of_generated_data_follows_the_rules():
    text = (ROOT / "skills/implement/references/planning.md").read_text(encoding="utf-8")
    parts = [json.loads(block) for block in re.findall(r"```json\n(\{\"id\".*?)```", text, re.S)]
    assert len(parts) == 2 and sum("llm_data" in p for p in parts) == 1
    assert [Plan.data_faults(p) for p in parts] == [[], []]


def test_skill_headers_can_be_read():
    for path in ROOT.glob("skills/*/SKILL.md"):
        name, description = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", path.read_text(encoding="utf-8")).groups()
        assert name == path.parent.name and ": " not in description and len(description) <= 1024, path
