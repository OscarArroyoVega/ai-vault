# Questions and plan

## Questions

Ask only what the code, the audit and good practice cannot settle: usually 3 to 6 questions. Before writing them, read how the project runs (package manager, test command, Docker files, CI, deployment, contribution rules), what tracing it already has (`.repo-audit/observe.json`), and run `<phoenix> facts`.

Save `.repo-audit/implement/questions.json`, then `<implement> questions <repo>`:

```json
{"questions": [{
   "id": "viewer", "question": "Where should Phoenix run?",
   "why": "One or two sentences: what depends on it, and what you found in this project.",
   "recommended": 0,
   "options": [{"label": "In Docker", "effect": "What it means here, with size, port, cost or risk."},
               {"label": "As a local program", "effect": "..."}],
   "finding": "only if it matters for one problem"}],
 "skipped": {"texts": "Why this standard question is not asked"}}
```

Two questions are standard. Ask them, or say under `skipped` why not:

- `viewer`: Phoenix in Docker, as a local program, or, if `facts` found one, the Phoenix that already runs. Offer only what can work here: Docker only if it is running, and with the free port that `facts` gives. If the project already has a tracing tool, keep that one and give this as the reason for skipping.
- `texts`: whether questions and answers are recorded in full, hidden, or masked, and for how long. Say plainly that no dataset can be made from hidden texts. Name the personal data that you saw in the code.

Others that often matter: where the first examples come from (real records, or invented because there are no users), who may be a paid judge and what it costs, whether evals run in CI, which team rule applies. The options the audit offers for a problem (`choice`) are asked by the page itself; do not repeat them.

If the answers raise a new question, write only the new ones and run `questions` again during `write-plan`. The earlier answers stay. Do this at most once.

## The plan

The job `write-plan` gives the `scope` (problems), the `calls` (AI calls to get tracing, a dataset and an eval), the `answers` and a `note`. Read the code each substep touches first. Look up the current version of every package you name; do not rely on memory. Save `.repo-audit/implement/plan.json`, then `<implement> plan <repo>` checks it and shows it as a draft:

```json
{"summary": "What the person has at the end, in two or three sentences.",
 "viewer": "http://127.0.0.1:6006",
 "steps": [{"id": "setup", "title": "Setup", "goal": "One sentence: what is true when it is done.",
   "substeps": [{"id": "tracing", "title": "Record the AI calls", "who": "claude",
     "what": "What will be done, in plain words, with anything the person might not expect.",
     "installs": ["arize-phoenix-otel==0.0.0"], "undo": "How to remove what it installs or starts.",
     "commands": ["what it runs outside the tests"], "files": ["app/tracing.py"],
     "feature": "support-answer", "findings": ["no-tracing"],
     "checks": [{"id": "arrives", "label": "A test call arrives with question, answer and model", "by": "command"}]}]}],
 "left_out": {"<problem or call id>": "Why it is not in the plan"}}
```

- `who` is `claude`, or `you` for what only the person can do: judge answers, look at a page, start a program in their own terminal, enter a key. A `you` substep has no command checks, and the work waits for it.
- `by` says what turns a check green. `command`: a command you run. `you`: the person ticks it. `data`: counted for the `feature`, with `needs` and, where marked, `at_least`:
  `good` (a good answer is described), `judged` (n), `examples` (n test examples), `bad` (n test examples of bad answers), `valid` (no errors in the dataset), `grader` (percent agreement with the person), `scored` (the eval ran).
- Labels are read by the person: write what is true, not what is run. "Phoenix answers", not "curl returns 200".
- `files` lists every file you expect to touch. The page points out any other.
- Every install belongs to the setup step, with its exact version, so that it is approved once. Think ahead: the eval's packages too.
- Every problem in the scope is in one or more `findings`, or in `left_out` with an honest reason. A paid call, a migration or production access is named in `what`.

### Steps to choose from

Setup comes first. Leave out what this repository does not need; 4 to 7 steps are usual.

1. **Setup**: Phoenix or the tool they have, the tracing packages, the packages of the eval, then one test call that arrives, and the person looking at it.
2. **Recording**: the fields the audit found missing on the chosen calls, such as prompt version, request ID and errors. Join it with the setup if it is one small change.
3. **Fixes**: the serious problems, with a test that fails first. One substep for each problem.
4. **Dataset**, one step for each chosen call: describe a good answer (`you`, check `good`), judge answers and approve examples (`you`, checks `judged`, `examples`, `bad`, `valid`). Aim for 20 test examples; use fewer only if the person said so, and say in the goal what a smaller number can show.
5. **Eval**, one step for each call: build it and check the grader against the person (`grader`, at least 90), then the first score (`scored`) if they approved its cost.
6. **Feedback**: the other problems, such as joining user feedback to the recorded call.
7. **Handover**: a short page in the repository on how to start Phoenix, read a trace, add examples and run the eval, with every command in it tried. If they want it, the tests in CI.

`change-step` works the same way: change that step in `plan.json`, and others only if they depend on it. Finished steps cannot change. Showing it is enough; the person approves it by starting it.
