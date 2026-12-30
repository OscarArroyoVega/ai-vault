# Building a step

## Before the first change

If the repository has uncommitted changes, ask what to do with them; never stash or discard them. Create one branch for the plan, such as `audit/implementation`. The repository's own rules for branches, commits and dependencies win over anything here.

## `build`

The job holds one substep: `what`, `files`, `installs`, `commands`, `checks`, and the person's `note` for the step or the substep. If it has `commits`, the person saw that version and wants the change in the note.

1. `<implement> say` what you start with.
2. Do what the substep says. Use the project's own package manager and lock file, and install into its own environment, never into the system's Python. For a fix, write the test first and record that it fails for the right reason: add `--should-fail`. A check needs a run that passes as well before it is green.
3. Record each command check: `<implement> run <repo> --check <step>/<substep>/<check> -- <command>`. It runs from the repository root without a shell, so no `cd`, `&&` or `$VAR`; use a small script when a check needs more. It must finish by itself, so start a server first and check it afterwards.
4. Commit only this substep's files, one commit for each substep. Nothing under `.repo-audit/`.
5. `<implement> built <repo> --substep <step>/<substep> --commit <sha> --summary "<what is true now, and what it does not cover>"`. Use `--no-change` if no file changed. It refuses while a command check is not green.
6. `<implement> next <repo>`.

A check that cannot pass is information. Find the cause; if the plan was wrong, ask: `<implement> stuck <repo> "<one question, with what you found and the choices>" --substep <step>/<substep>`. The answer comes back as the `note` of the same job. A reply that does not clearly allow something is a no. Before asking, save your uncommitted edits as a patch in `.repo-audit/` and restore the files.

After a requested change, commit on top and record the checks again; the old results no longer count.

## Datasets

The person does this on the Data tab, and `next` gives you `collect` when they start. Follow [evaluating.md](../../audit/references/evaluating.md) from there. Once the setup is done, Phoenix is often the easiest source: the export script reads `GET /v1/projects/<project>/spans?span_kind=LLM&start_time=...` page by page (`next_cursor`), and takes

- `input` from the last `llm.input_messages.N.message.content` with the role `user`, not from `input.value`, which holds the whole request;
- `output` from `llm.output_messages.0.message.content`, or its `contents.N.message_content.text`;
- `context` from the earlier messages, `version` from `llm.prompt_template.version`, `request_id` from `metadata.request_id` or else the span id, `conversation` from `session.id`.

Leave out test calls. One user turn with tool calls makes several spans: keep the last one, which holds the answer. If there are too few recorded answers, say how many there are and let the person choose between waiting and invented questions.

The Data tab checks the approved examples after each change: missing texts, personal data, copies between tuning and test, copies inside the test, size, balance and invented questions. The person corrects them there; you never edit their examples.

## Evals

Build the eval as described under "`eval-<feature>`: build the eval" in [evaluating.md](../../audit/references/evaluating.md): `<guide> examples` first, then a command with `--cases`, `--out` and `--recorded`, then

`<guide> evaluate <repo> --feature <id> --label "Grader check" --recorded-only -- <command>`

It writes the approved examples to `evals/<feature>/` and compares the grader with the person. The checks `grader` and `scored` turn green from its result. Commit the examples with the eval. Run it without `--recorded-only` only if the approved step names the cost.

## `undo-step`

Revert the listed `commits`, newest first, with `git revert`; do what `undo` says, and nothing more. If that deletes recorded calls or a volume, ask first with `stuck --step <step>`. Run the project's tests, then `<implement> undone <repo> --step <step>`. The step is then ready to start again.
