# Solving problems

The person picks problems on the page, one or several, in any order. `<guide> next <repo>` prints the oldest job:

```json
{"do": "plan", "finding": "refund-window-untested", "note": "what the person wrote", "option": "the option they chose"}
```

Do that job for that problem only, then run `next` again. Never start on a problem nobody picked. If you could suggest an order, say so in the chat.

Before the first fix: if the repository has uncommitted changes, ask in the chat what to do with them. Never stash or discard them. Then create one branch for the audit, such as `audit/fixes`, from the current commit. The repository's own rules for branches, commits and plan files win over anything here.

## `plan`

Read the code the fix touches, how the repository runs its tests, and its contribution rules (`CLAUDE.md`, `CONTRIBUTING.md`). Save `.repo-audit/plans/<finding id>.json`:

```json
{"change": "What will change, in plain words.",
 "files": ["app/refunds.py", "tests/test_refunds.py"],
 "check": "The new tests fail on today's code and pass after the fix."}
```

Follow the note and the chosen option. Name every file you expect to touch: search the tests and documents for the names, counts and behaviour you will change. Say in `change` if the fix needs a new dependency, a paid model call, a data migration or production access, or builds on another problem that is not solved yet. Then `<guide> plan <repo> --finding <id>`. Change no code yet: a job with `"do": "plan"` is not an approval.

If the job already has a `plan`, the person asked for a different one: revise it from the note.

## `fix`

The plan is approved. If the job has a `commit`, the person reviewed that version and wants the change in the note.

1. Write the test or eval first. For broken code, record that it fails today:
   `<guide> run <repo> --finding <id> --label "New test, before the fix" --should-fail -- <command>`
   For a missing test of code that already works, break the code on purpose, record that the test fails with the label "New test, with the code broken on purpose" and `--should-fail`, and restore it.
   The failure must be the wrong behaviour itself. An import or setup error proves nothing: correct the test and record it again.
   Use the repository's own test command. If it needs a virtual environment or settings that are missing, create them outside the repository and say in the summary which command the person can run themselves.
2. Make the smallest change that fixes the problem, and record the check again with the label "New test, after the fix". Record the repository's own tests with the label "All tests". A failure that was there before needs its own recorded run on the starting commit.
3. An eval needs cases with their expected results and a grader in code. Mark invented cases as invented. Do not run a paid model unless the approved plan says so; say that the eval has no score yet.
4. Commit only this problem's files, one commit per problem. Do not push. After a change the person asked for, commit on top; if that commit alone does not show the whole fix, combine this problem's own unpushed commits when they are the latest ones, and otherwise say in the summary which commit came before.
5. `<guide> change <repo> --finding <id> --commit <sha> --summary "<what changed and what it does not cover>"`

## `undo`

`git revert` this problem's commits, run its tests again, then `<guide> undone <repo> --finding <id>`. If a later fix depends on it, ask first.

## When you need the person

`<guide> stuck <repo> "<one question>" --finding <id>`, then `next`. Use it when a fix needs a file, dependency or behaviour the plan did not name, or when it does not work. First save your own uncommitted edits for this problem as a patch in `.repo-audit/`, new files included, and restore the files, because the person may work on another one meanwhile. Their reply comes back as the `note` of the same job, with your `question`. A reply that does not clearly allow something is a no.
