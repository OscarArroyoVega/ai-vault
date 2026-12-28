# Repo evals auditor

A Claude Code plugin that maps a repository, finds where tests, evals, datasets, guardrails, tracing and feedback loops are missing or unreliable, and guides you through fixing the ones you choose. Nothing in your code changes before you approve a plan.

## Use

Unzip, then in Claude Code (Python 3.11 or later and git are needed, no packages):

```
/plugin marketplace add /path/to/repo-evals-auditor
/plugin install repo-evals-auditor@repo-evals
```

Restart, open your project and run `/repo-evals-auditor:audit`. A page opens in your browser. First you check a diagram of your systems. Then you get the map of problems:

- **Map**: your systems, with each problem as a number on the system it belongs to, coloured by priority.
- **Index**: every problem with its fix, priority and state. Filter it by state, category or system.
- **One problem at a time**: open any number, in any order. See what can go wrong now and after the fix, then choose Fix it, Later or Not a problem. Claude writes a plan, you approve it, Claude makes the fix, and you review its diff and recorded checks: keep it, ask for changes or undo it.

Three more places sit beside the map:

- **Observe**: each AI call, and whether its input, output, model, prompt version, cost, time, errors and request ID are recorded. Claude can plan what is missing, with the tracing you have or with OpenTelemetry.
- **Review**: you read recorded answers one at a time and say good, bad or not sure. The ones you approve become examples, split into tuning and test.
- **Evals**: your app scored on the test examples, with the likely range, normal use and known failures apart, and how often the grader agrees with you.

To go straight to these for one feature, run `/repo-evals-auditor:evaluate`.

Several problems can be under way at once; Claude takes them one after the other. The state label says who has the next move: To decide, Claude is planning, Approve the plan, Claude is fixing, Question for you, Review the fix, Solved, Later or Not a problem.

Fixes go to a new branch, one commit each. Nothing is pushed or merged. You can also answer in the chat, for example when Claude Code runs on another machine. If Claude Code was closed, write "continue the audit". The ranked report is written to `.repo-audit/report.md`, which git ignores. [Example report](examples/support-bot-report.md).

## How it works

1. `scan_repo.py` lists candidate files. An architecture agent reads the code and maps the systems.
2. Test, evals and improvement-loop specialists each look for gaps. All agents have read-only tools.
3. `check_findings.py` rejects any finding whose quoted code is not there, or whose "missing" item can be found.
4. A separate reviewer tries to disprove each finding.
5. `guide.py` shows the page and hands Claude one job at a time. It refuses findings that fail the evidence check, a fix whose plan you did not approve, and any step out of order. It warns you when a fix touched a file the plan did not name. Diffs come from git, and check results from the commands it ran.

The page runs on your computer only (`127.0.0.1`), needs the key in its address, and loads nothing from the internet. It stops after 12 hours unused.

While the audit part runs, a hook blocks file edits outside `.repo-audit/`. Shell commands are not blocked, so the audit also compares every file before and after and reports any change. If an audit is interrupted, run `python scripts/audit_session.py finish <repo>`; the block also expires after three hours. After that, keeping to the approved plan is an instruction to Claude, not a technical barrier, so do review each diff.

### Recorded answers

- Claude writes a script that only reads your data. You read it and run it yourself, so the plugin never holds your production keys.
- On import, emails, long numbers and secrets are masked and the raw file is deleted. **Names and addresses are not recognised**: you remove them and confirm it before an example goes into git.
- Cases stay in `.repo-audit/cases/`, outside git. Those older than 30 days are deleted the next time the guide is used, not by a timer.
- Claude does not read cases unless you ask for its suggestions. A hook blocks the plain ways to open them; it cannot catch every shell command. "Fix this one" also shows Claude that case, and approved tuning examples are open to it.
- A test example that you ask Claude to fix moves to the tuning side, because it cannot measure its own fix.
- One case in ten comes back without its label, to see if you agree with yourself.

## Checking the auditor

`pytest tests` checks the scripts. `benchmarks/` holds four small repositories: three with planted gaps and one healthy. Copy a `repo` folder elsewhere, audit the copy so the answers stay hidden, then:

```
python scripts/score_benchmark.py benchmarks/support-bot/expected.json <copy>/.repo-audit/findings.json
```

Matching uses the area, file and keywords, so read the findings as well as the score.

`scripts/find_llm_calls.py` comes from the agentic-architecture-auditor skill. The page uses Google Sans, bundled under the SIL Open Font License (`ui/fonts/OFL.txt`).
