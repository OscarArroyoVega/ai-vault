---
name: evaluate
description: Guides a person, on a local page, from recorded AI answers to an eval they can trust. They read real answers one by one, approve examples, and the app is scored on them. Use when someone wants to review or label AI outputs, build an eval or dataset from production data, check what an AI feature records, or see whether a prompt or model change made answers worse.
---

# Evaluate one AI feature

This is for someone who already knows which feature they care about and does not want a whole plan. The commands and the meaning of `<guide>`, `<scripts>` and `<repo>` are in [the audit skill](../audit/SKILL.md); read it first. Its rules apply, except that files outside `.repo-audit/` may change for one purpose, tracing and the eval, and only after the person approved that plan on the page. Do not fix what is wrong in the software itself: add it to the improvement report with `python ${CLAUDE_PLUGIN_ROOT}/scripts/implement.py found <repo>`, as under "What you see on the way" in [building.md](../implement/references/building.md).

1. If the guide was already used here and shows the problems, run `<guide> open <repo> --evaluate` without `--new` and go to step 4. After an interruption, open it the same way and go on with the first unfinished step. Always add `--evaluate` here: without it the page is the site of the audit, which has no review of a single feature.
2. Otherwise do step 1, "Map", of the audit skill, without its "Start", and with `<guide> open <repo> --new --evaluate`, which opens the page in the browser. Map only the feature the person named and what it uses, and give the same limit to the `observability-specialist`. There are no other specialists to start. If they named none, map the repository.
3. Skip the search for problems: save `{"findings": []}` in `.repo-audit/findings.json`, run `python <scripts>/audit_session.py finish <repo>` and `<guide> problems <repo>`.
4. Tell the person in the chat that Observe shows what each AI call records, and that "Collect and judge its answers" starts the loop. Then take one job at a time from `<guide> next <repo>` until it prints `{"do": "finish"}` (they can also say it in the chat: `<guide> answer <repo> '{"finish": true}'`): `collect`, `suggest`, `draft` and `evaluate` are in [evaluating.md](../audit/references/evaluating.md), `plan`, `fix` and `undo` in [solving.md](../audit/references/solving.md).
5. End with `<guide> done <repo> "<which branch holds the work, and what to do next>"`. Say what was built, what is still open and what could not be verified. Leave the page open and go on with `next`: the person can still judge answers or run the eval.
