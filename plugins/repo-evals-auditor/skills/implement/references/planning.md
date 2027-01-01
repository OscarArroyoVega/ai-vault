# Questions and plan

## What belongs in the plan

The plan adds tracing, tests, datasets and evals. It does not change what the software does. The reason is also practical: a fix made before there is a score can never be shown to have helped.

The `scope` of a job has the gaps to close. `show with a test, do not fix` has problems of the software for which the person wants a test: it shows the problem today and is marked as expected to fail, so that the suite stays green and the mark has to go once somebody fixes it.

An older audit may have filed broken behaviour under `test`. Before the questions, and before you rewrite a draft that was made with an older version, look at each gap in `.repo-audit/findings.json`: if closing it would change what users get, change its `area` to `bug`, `guardrail` or `other`. Then run `<guide> problems <repo>` and say in the chat which ones you moved to the improvement report.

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

Others that often matter: where the first examples come from (real records, or invented because there are no users), who may be a paid judge and what it costs, whether evals run in CI, which team rule applies. The options the audit offers for a gap (`choice`) are asked by the page itself; do not repeat them. Do not ask how a bug should be fixed: that decision is written in the improvement report.

If the answers raise a new question, write only the new ones and run `questions` again during `write-plan`. The earlier answers stay. Do this at most once.

## The plan

The job `write-plan` gives the `scope` (gaps), the problems to `show with a test`, the `calls` (AI calls to get tracing, a dataset and an eval), the `answers` and a `note`. Read the code each substep touches first. Look up the current version of every package you name; do not rely on memory. Save `.repo-audit/implement/plan.json` and its diagrams beside it (see "The diagrams"), then `<implement> plan <repo>` checks both and shows them as a draft:

```json
{"summary": "What the person has at the end, in two or three sentences.",
 "viewer": "http://127.0.0.1:6006", "project": "<name of the project in Phoenix>",
 "steps": [{"id": "setup", "title": "Setup", "goal": "One sentence: what is true when it is done.",
   "substeps": [{"id": "tracing", "title": "Record the AI calls", "who": "claude",
     "what": "What will be done, in plain words, with anything the person might not expect.",
     "installs": ["arize-phoenix-otel==0.0.0"], "undo": "How to remove what it installs or starts.",
     "commands": ["what it runs outside the tests"], "files": ["app/tracing.py", "app/main.py"],
     "app": {"app/main.py": "Starts the recording once. Answers stay the same, also when Phoenix is off."},
     "feature": "support-answer", "findings": ["no-tracing"],
     "checks": [{"id": "arrives", "label": "A test call arrives with question, answer and model", "by": "command"}]}]}],
 "left_out": {"<problem or call id>": "Why it is not in the plan"}}
```

- `who` is `claude`, or `you` for what only the person can do: judge answers, look at a page, start a program in their own terminal, enter a key. A `you` substep has no command checks, the work waits for it, and it needs a `guide` (see below).
- `by` says what turns a check green. `command`: a command you run. `you`: the person ticks it. `data`: counted for the `feature`, with `needs` and, where marked, `at_least`:
  `good` (a good answer is described), `judged` (n), `examples` (n test examples), `bad` (n test examples of bad answers), `valid` (no errors in the dataset), `grader` (percent agreement with the person), `scored` (the eval ran). One more needs no `feature`: `rows` (every row of the list has a verdict and none is wrong), for a substep whose guide has the task `list`.
- Each substep is built by a helper with an empty context, which sees the plan, the person's answers and the results of the earlier substeps, but not this conversation. So write `what` to be understood alone, with every name, address and decision it needs. One substep is one piece of work with one commit. Small ones in a row (at most 3 files and 2 checks, without installs or files under `app`) are done by one helper, so do not join work only to save a substep.
- Labels are read by the person: write what is true, not what is run. "Phoenix answers", not "curl returns 200".
- `files` lists every file you expect to touch. The page points out any other.
- `app` names the files of the software among them, each with the reason why its users notice nothing. Recording the AI call is the only good reason, with the least lines that do it. Files that the plan itself creates, tests, evals, documents and tool settings do not need it. If recording makes a text on the page untrue, such as "we store nothing", ask the person in a question whether that text may change.
- Every install belongs to the setup step, with its exact version, so that it is approved once. Think ahead: the eval's packages too.
- Every gap and every problem to show is in one or more `findings`, or in `left_out` with an honest reason. A paid call, a migration or production access is named in `what`.

### The guide of a part that is the person's

"Check the list" is not enough: the person has to know why, where to go, what to do there, and how to tell right from wrong. Every `you` substep has a `guide`, and the page draws it with a diagram:

```json
{"id": "confirm", "title": "Check the answer key", "who": "you", "what": "Read the 20 rows that Claude wrote.",
 "guide": {"task": "list",
   "why": "The test calls the search right when it finds these words. A wrong row makes a wrong test.",
   "from": ["The price rules", "20 pairs Claude chose"], "to": ["Test of the search", "First score"],
   "wrong": "The test then passes on a search that misses a rule, and nobody notices.",
   "steps": ["Press “Open the list”.", "Read the rule, then the words under it.", "Press “Right” if the words are in the rule and state its limit. If not, press “Wrong” and write what it should say."],
   "examples": [{"text": "Rule: “Refunds within 30 days.” Words: refund, 30 days", "answer": "Right", "because": "the limit is there."},
                {"text": "Rule: “Refunds within 30 days.” Words: refund", "answer": "Wrong", "because": "the limit is missing."}],
   "minutes": 10, "expert": "somebody from the billing team"},
 "checks": [{"id": "rows", "label": "All rows are right", "by": "data", "needs": "rows"}]}
```

- `task`: `label` (judge the answers of an AI call; the substep names the `feature`), `list` (check rows that you wrote, such as the expected results of a test), `look` (read a recorded call, a page, a result), `other` (no data, such as pushing a branch; `why` and `steps` are enough).
- `from` and `to` are the boxes of the diagram: where the data comes from, and what is built on it. At most 3 each, in a few words.
- `steps` name the button or the place, one action each. The buttons on the page are "Open the answers" (or "Start here" before they are collected), "Open the list" and "Read the recorded calls".
- `label` and `list` need `examples` from this project, invented but realistic, with at least one right and one wrong, and `expert`: who knows the subject and reviews it later. `look` needs `see`: what is there when it is right.
- `good`, for `label`: your proposal for what a good answer is, from the prompt and the code. The person accepts or edits it.
- `open` has the places outside the page, `{"label": "Open the app", "url": "http://127.0.0.1:5173"}`. Leave it out if the address is known only after a step is built. Before the person's turn, the job `prepare` completes the guide.

Plan data that only needs reading as a `list`, not as a file the person has to find. Do not ask the person to read a file, a terminal or raw JSON.

### The first data is a beta

The first labels are mostly made by a developer, or by you if the person asks for it on the page. They show that recording, dataset, grader and score work together. So do not let a plan wait for a specialist, and say in the goals of the dataset and the eval what such a score can show: that the pipeline works. The page keeps the review by the `expert` as an open task, and marks the data and the score as beta until then.

### The diagrams

The person approves the plan by looking at it on their own system: where it acts, where calls are recorded and how they reach the viewer, what each test tests, how a score comes about. The page draws this from `.repo-audit/implement/diagram.json`. Write it after the plan, from the plan:

```json
{"pieces": [
   {"id": "recorder", "name": "Recording code", "kind": "record", "about": "Sends each AI call to Phoenix. Off unless turned on", "by": "setup/tracing"},
   {"id": "phoenix", "name": "Phoenix", "kind": "viewer", "about": "In Docker, on this computer only", "by": "setup/phoenix"},
   {"id": "refund-tests", "name": "Test of the refund limit", "kind": "test", "about": "Expected to fail until the bug is fixed", "by": "tests/refund"}],
 "links": [
   {"from": "<system id>", "to": "recorder", "by": "setup/tracing", "what": "question, answer, model, cost, errors"},
   {"from": "recorder", "to": "phoenix", "by": "setup/tracing", "what": "over HTTP, port 6006"},
   {"from": "refund-tests", "to": "<system id>", "by": "tests/refund", "what": "a refund above the limit"}]}
```

- A piece is something the plan adds or uses. `kind`: `record` (code that records), `viewer` (where calls are looked at), `test`, `data` (examples, lists, verdicts), `eval` (grader, score), `other` (a document, a check on GitHub). `by` is the substep that adds it. For something that is there already, write `"exists": true` instead.
- A link joins a piece with a system of the map (its `id` in `.repo-audit/map.json`) or with another piece, in the direction in which the data goes; a test points to what it tests. `by` is the substep that makes the link. `what` stands on the line: what goes along it, or what is tested, in 3 to 6 words.
- Draw the whole way: AI call, recording, viewer; and answers, examples, grader, score.
- Join what belongs together: at most 14 pieces and 36 links, and 6 to 11 pieces read best. `name` has at most 44 characters, `about` 110, `what` 70. Every step needs at least one piece or link.
- Each file under `app` needs a link of the same substep to the system it belongs to, so that the person sees where the software is touched. The script checks this.

When the plan changes, change the diagrams too. For the job `draw` the plan is there already: write only `diagram.json` for it and run `<implement> diagram <repo>`.

### Steps to choose from

Setup comes first. Leave out what this repository does not need. Aim for 4 to 6 steps and about 20 checks, which can be finished in a few sittings; the script refuses more than 8 steps or 35 checks. Start with one AI call. What does not fit goes to `left_out`, "for a next plan".

1. **Setup**: Phoenix or the tool they have, the tracing packages, the packages of the eval, then one test call that arrives, and the person looking at it (`look`).
2. **Recording**: the fields the audit found missing on the chosen calls, such as prompt version, request ID and errors. Join it with the setup if it is one small change.
3. **Tests**: the missing tests of code that works, and the tests that show a problem without fixing it. Join them in few substeps.
4. **Dataset**, one step for each chosen call: describe a good answer (`you`, check `good`), judge answers and approve examples (`you`, checks `judged`, `examples`, `bad`, `valid`). It is one substep with the task `label`. Aim for 20 test examples; use fewer only if the person said so, and say in the goal what a smaller number can show.
5. **Eval**, one step for each call: build it and check the grader against the person (`grader`, at least 90), then the first score (`scored`) if they approved its cost. This is the score of the software as it is today, before anybody fixes anything: later fixes are compared with it.
6. **Feedback**: storing the user feedback that exists together with the recorded call it is about.
7. **Handover**: a short page in the repository on how to start Phoenix, read a trace, add examples and run the eval, with every command in it tried, on how the specialist reviews the data on the Data tab, and on how to use the improvement report: fix one thing, remove the mark of its test, run the eval again. If they want it, the tests in CI.

`change-step` works the same way: change that step in `plan.json` and in `diagram.json`, and others only if they depend on it. Finished steps cannot change. Showing it is enough; the person approves it by starting it.
