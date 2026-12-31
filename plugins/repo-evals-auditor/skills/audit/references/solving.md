# Tracing and evals the person asked for

On the pages Observe and Evals the person can ask for tracing (`record-<call>`), an eval (`eval-<feature>`) or a better grader (`grader-<feature>`). This is the only work here: findings of the audit are not solved this way, and nothing changes what the software does. `<guide> next <repo>` prints the oldest job:

```json
{"do": "plan", "finding": "eval-support-answer", "note": "what the person wrote"}
```

Do that job only, then run `next` again. Never start on something nobody asked for.

Before the first change: if the repository has uncommitted changes, ask in the chat what to do with them. Never stash or discard them. Then create one branch, such as `audit/evals`, from the current commit. The repository's own rules for branches, commits and plan files win over anything here.

## `plan`

Read the code the work touches, how the repository runs its tests, and its contribution rules (`CLAUDE.md`, `CONTRIBUTING.md`). Save `.repo-audit/plans/<finding id>.json`:

```json
{"change": "What will change, in plain words.",
 "files": ["evals/support_answer.py", "evals/README.md"],
 "check": "The grader agrees with the person on the tuning examples, and notices the answers built to fool it."}
```

Follow the note. Name every file you expect to touch: search the tests and documents for the names, counts and behaviour you will change. Say in `change` if a file of the software itself is touched and why it still does the same, and if the work needs a new dependency, a paid model call, a data migration or production access. Then `<guide> plan <repo> --finding <id>`. Change no code yet: a job with `"do": "plan"` is not an approval.

If the job already has a `plan`, the person asked for a different one: revise it from the note.

## `fix`

The plan is approved. If the job has a `commit`, the person reviewed that version and wants the change in the note.

1. Write the test first, and record that it fails while the recording or the grader is not there yet:
   `<guide> run <repo> --finding <id> --label "New test, before the work" --should-fail -- <command>`
   The failure must be the missing behaviour itself. An import or setup error proves nothing: correct the test and record it again.
   Use the repository's own test command. If it needs a virtual environment or settings that are missing, create them outside the repository and say in the summary which command the person can run themselves.
2. Make the smallest change, and record the check again with the label "New test, after the work". Record the repository's own tests with the label "All tests". A failure that was there before needs its own recorded run on the starting commit.
3. An eval needs cases with their expected results and a grader in code. Mark invented cases as invented. Do not run a paid model unless the approved plan says so; say that the eval has no score yet.
4. Commit only the files of this work, in one commit. Do not push. After a change the person asked for, commit on top; if that commit alone does not show the whole work, combine its own unpushed commits when they are the latest ones, and otherwise say in the summary which commit came before.
5. `<guide> change <repo> --finding <id> --commit <sha> --summary "<what changed and what it does not cover>"`

## `undo`

`git revert` its commits, run its tests again, then `<guide> undone <repo> --finding <id>`. If later work depends on it, ask first.

## When you need the person

`<guide> stuck <repo> "<one question>" --finding <id>`, then `next`. Use it when the work needs a file, dependency or behaviour the plan did not name, or when it does not work. First save your own uncommitted edits as a patch in `.repo-audit/`, new files included, and restore the files, because the person may work on another one meanwhile. Their reply comes back as the `note` of the same job, with your `question`. A reply that does not clearly allow something is a no.
