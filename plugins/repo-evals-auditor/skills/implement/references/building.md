# Building a step

## Before the first change

If the repository has uncommitted changes, ask what to do with them; never stash or discard them. Create one branch for the plan, such as `audit/implementation`. The repository's own rules for branches, commits and dependencies win over anything here.

## `build`

`<implement> job <repo>` prints one substep: `what`, `files`, `installs`, `commands`, `checks` with their state, and the person's `note` for the step or the substep. `decisions` has the person's answers, and `done before` the results of the earlier substeps, with what they left `for later`. If it has `commits`, the person saw that version and wants the change in the note.

You start with an empty context, and so does whoever comes after you. If checks are already recorded or files are changed but not committed, an earlier helper stopped halfway: look at `git status`, `git log` and the patches in `.repo-audit/` before you begin.

1. `<implement> say` what you start with.
2. Do what the substep says. Use the project's own package manager and lock file, and install into its own environment, never into the system's Python. For something new, such as the recording, write the test first and record that it fails for the right reason: add `--should-fail`. A check needs a run that passes as well before it is green.
3. Record each command check: `<implement> run <repo> --check <step>/<substep>/<check> -- <command>`. It runs from the repository root without a shell, so no `cd`, `&&` or `$VAR`; use a small script when a check needs more. It must finish by itself, so start a server first and check it afterwards.
4. Commit only this substep's files, one commit for each substep. Nothing under `.repo-audit/`.
5. `<implement> built <repo> --substep <step>/<substep> --commit <sha> --summary "<what is true now, and what it does not cover>" --later "<what others must know>"`. The summary is for the person. `--later` is for the next helpers, who do not see your work: a port, a command that works, a trap you found, a program that still runs. Leave out what the code or the plan already says; without anything to say, leave out `--later`. Use `--no-change` if no file changed. It refuses while a command check is not green, and when the commit changes a file of the software that the step does not name under `app`. Then take that part out of the commit; if it was a fix, add it with `found`. Only if the recording cannot work without that file, ask with `stuck` and name the file.
6. Do what `built` prints: go on with the next small substep, or stop and report.

A check that cannot pass is information. Find the cause; if the plan was wrong, ask: `<implement> stuck <repo> "<one question, with what you found and the choices>" --substep <step>/<substep>`. The answer comes back as the `note` of the same job. A reply that does not clearly allow something is a no. Before asking, save your uncommitted edits as a patch in `.repo-audit/` and restore the files.

After a requested change, commit on top and record the checks again; the old results no longer count.

## `prepare`: get a part of the person ready

The next part is the person's, and they should find everything in place: no file to look for, no program to start, no address to guess. The job has the `guide` of the part, or none if the plan is from an older version. Save `.repo-audit/implement/prepared.json`, then `<implement> prepared <repo> --substep <step>/<substep>`:

```json
{"guide": {"...": "the whole guide, as in planning.md, now with what you know"},
 "project": "<project in Phoenix>",
 "list": {"id": "refund-words", "title": "Words of the price rules", "question": "Are the words in the rule, and do they state its limit?", "file": "tests/data/pairs.json",
   "rows": [{"id": "r1", "title": "Refund after 30 days", "show": {"The rule": "...", "Words the test looks for": "refund, 30 days"}, "link": "https://... the source, if there is one"}]}}
```

- Leave out `guide` if the one of the plan is complete. Without one, write it as under "The guide of a part that is the person's" in [planning.md](planning.md). Keep what the part asks; only explain it.
- **`list`**: one row for each thing to judge, at most 200. `question` is answered with right or wrong for every row, so ask one thing. Under `show`, put the source first and then what you made from it, in full, so that the person can decide without opening another file. `file` is where the data is in the repository. Never put recorded answers of users into a list.
- **`look`**: start the app and Phoenix if they are not running, and check that both answer. Put the address of the app in `open`, and in `steps` a question the person can copy. Set `project`, so that the page can show the recorded calls itself. Say in your report which programs still run.
- Never do the person's part: no tick, no verdict, and no call in their name that the plan does not allow.

## `correct-list`: the person found wrong rows

The job has `wrong rows`, each with what the person said. Correct them in `file`, look for the same mistake in the other rows, run the tests that use the file, and commit. Then write the whole list again to `prepared.json`, with the same `id` and the same row ids, and run `<implement> prepared <repo> --substep <step>/<substep> --commit <sha>`. Verdicts stay on rows that did not change, and the person checks the changed ones again. If you think that the person is mistaken, do not argue in the row: ask with `stuck`.

## A test for a missing test, and a test that shows a problem

For code that works and had no test: write the test, break the code on purpose, record the failure with `--should-fail`, take the change back with `git restore <file>` and record that it passes. Do this only in a file without uncommitted changes, and make no copies outside the repository.

For a problem of the software that the person wants shown: write a test that asks for the right behaviour, and only for what is wrong under every option of the finding's `choice`. Record it without a mark and with `--should-fail`; it has to fail because of the problem itself. Then mark it as expected to fail, with the finding's title as the reason, and record it again: now the command passes. Use the strict mark of the test tool, so that the suite complains once the problem is gone: `@pytest.mark.xfail(strict=True, reason="...")`, `test.fails` in Vitest, `test.failing` in Jest. Do not touch the code itself.

## What you see on the way

Bugs, wrong or missing safeguards, outdated documents, slow or costly calls, better prompts: write them down when you see them and go on with the substep. Save `.repo-audit/implement/found.json` as `{"findings": [...]}`, in the format of [standards.md](../../audit/references/standards.md), and run `<implement> found <repo> --substep <step>/<substep>`. The area is `bug`, `guardrail` or `other`; evidence is quoted from the code and checked, as in the audit. `why` says what happens and to whom, `action` what you would do. Write it for somebody who has not seen this conversation, and add only what you verified in the code. Never quote a recorded answer there.

## Datasets

The person does this on the Data tab, and `next` gives you `collect` when they start. Follow [evaluating.md](../../audit/references/evaluating.md) from there. Once the setup is done, Phoenix is often the easiest source: the export script reads `GET /v1/projects/<project>/spans?span_kind=LLM&start_time=...` page by page (`next_cursor`), and takes

- `input` from the last `llm.input_messages.N.message.content` with the role `user`, not from `input.value`, which holds the whole request;
- `output` from `llm.output_messages.0.message.content`, or its `contents.N.message_content.text`;
- `context` from the earlier messages, `version` from `llm.prompt_template.version`, `request_id` from `metadata.request_id` or else the span id, `conversation` from `session.id`;
- `trace` as `<viewer>/redirects/spans/<context.span_id>`, which opens the call in Phoenix 14.2 or later, and `facts` with the model and the tokens. The person sees both beside the answer.

Leave out test calls. One user turn with tool calls makes several spans: keep the last one, which holds the answer. If there are too few recorded answers, say how many there are and let the person choose between waiting and invented questions.

The Data tab checks the approved examples after each change: missing texts, personal data, copies between tuning and test, copies inside the test, size, balance and invented questions. The person corrects them there; you never edit their examples. Examples that you labelled in a `draft` job from answers of real users stay out of git until a person has read them for names.

## Evals

Build the eval as described under "`eval-<feature>`: build the eval" in [evaluating.md](../../audit/references/evaluating.md): `<guide> examples` first, then a command with `--cases`, `--out` and `--recorded`, then

`<guide> evaluate <repo> --feature <id> --label "Grader check" --recorded-only -- <command>`

It writes the approved examples to `evals/<feature>/` and compares the grader with the person. It also prints who checked the examples last. If that was you, a model that grades like you proves little: say so in the summary. The checks `grader` and `scored` turn green from its result. Commit the examples with the eval. Run it without `--recorded-only` only if the approved step names the cost.

## `undo-step`

Revert the listed `commits`, newest first, with `git revert`; do what `undo` says, and nothing more. If that deletes recorded calls or a volume, ask first with `stuck --step <step>`. Run the project's tests, then `<implement> undone <repo> --step <step>`. The step is then ready to start again.
