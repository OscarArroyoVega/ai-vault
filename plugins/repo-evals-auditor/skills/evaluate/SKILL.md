---
name: evaluate
description: Guides a person, on a local page, from recorded AI answers to an eval they can trust. They read real answers one by one, approve examples, and the app is scored on them. Use when someone wants to review or label AI outputs, build an eval or dataset from production data, check what an AI feature records, or see whether a prompt or model change made answers worse.
---

# Evaluate one AI feature

This is the second half of the audit skill, for someone who already knows which feature they care about. The rules, the commands and the meaning of `<guide>`, `<scripts>` and `<repo>` are in [the audit skill](../audit/SKILL.md); read it first. All of its rules apply.

1. If the guide was already used here and shows the problems, run `<guide> open <repo>` without `--new` and go to step 4.
2. Otherwise do step 1, "Map", of the audit skill. Map only the feature the person named and what it uses, and give the same limit to the `observability-specialist`. There are no other specialists to start. If they named none, map the repository.
3. Skip the search for problems: save `{"findings": []}` in `.repo-audit/findings.json`, run `python <scripts>/audit_session.py finish <repo>` and `<guide> problems <repo>`.
4. Tell the person in the chat that Observe shows what each AI call records, and that "Review its answers" starts the loop. Then take jobs from `<guide> next <repo>` as in step 3 of the audit skill, following [evaluating.md](../audit/references/evaluating.md) and [solving.md](../audit/references/solving.md), and end as in its step 4.
