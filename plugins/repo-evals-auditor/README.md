# Repo evals auditor

A Claude Code plugin that maps a repository, finds where tests, evals, datasets, tracing and feedback loops are missing or unreliable, builds them in one run, and then helps people turn a generated first version of the data into data they can trust.

| Step | Skill | What it does | Where the data comes from |
| --- | --- | --- | --- |
| 1 | `audit` | Finds the gaps in your tests, evals, data and recording. Changes nothing | |
| 2 | `implement` | The full first run: the audit if there is none, one plan, one approval, then tracing, tests, datasets, evals and a first score | **An LLM generates it**, and it is labelled so everywhere |
| 3 | `annotate` | People check, correct and label the data, add their own examples, and review it with a specialist | The data of step 2, a dataset you had, what people write, and step 4 |
| 4 | `collect` | Brings in real user interactions, which are then judged in step 3 | Real users |

Steps 3 and 4 repeat: the dataset grows, and the score says more each time. On the way, an improvement report (`.repo-audit/improve.md`) lists the bugs and other things Claude found. Your software is not fixed on purpose: without a score, nobody can show that a fix helped.

### What is LLM-generated is always labelled

Two things are kept apart for each example, and both go into git with it:

- **Who wrote it**: an LLM, a person, an earlier dataset, or a real user. This never changes.
- **Who checked it last**: only an LLM, a developer, or a specialist. This gets better with each review.

So an LLM-generated example that a specialist approved is still LLM-generated. You see both on the page, in the `label` of each line in `evals/<feature>/`, and as totals in `evals/<feature>/DATASET.md`. Each kind of question has its own score, and they are never added up. The score of the first run shows that the pipeline works. How good your software is in use, only real questions that people judged can show.

## Use

Unzip, then in Claude Code (Python 3.11 or later and git are needed, no packages):

```
/plugin marketplace add /path/to/repo-evals-auditor
/plugin install repo-evals-auditor@repo-evals
```

Restart, open your project and run `/repo-evals-auditor:implement`. A site opens in your browser. The run begins with the audit, asks you a few questions, shows one plan, and builds it after you approve it.

To see only what is missing, run `/repo-evals-auditor:audit`. If there is an audit already, the site shows it, with a button to run it again.

The audit works like this. First you check a diagram of your systems. Then you get the result:

- **Map**: your systems, with everything that was found as a number on the system it belongs to, coloured by priority.
- **Index**: the same as a list. Filter it by kind or system.
- **One at a time**: open any number to see what can go wrong, what to do and the evidence in the code. If it is wrong, say why, and it leaves the reports.
- **Report**: the whole result as one document, which you can copy.
- **Observe**: each AI call, and whether its input, output, model, prompt version, cost, time, errors and request ID are recorded.
- **Improve**: the improvement report. Each entry says what happens, where, and a suggested fix, and can be copied alone: as a task, as an issue, or for Claude Code.

There are two files, which git ignores: `.repo-audit/report.md` with the gaps ([example](examples/support-bot-report.md)) and `.repo-audit/improve.md` with what to improve ([example](examples/support-bot-improve.md)).

A new audit replaces the one on the page. The earlier reports are kept in `.repo-audit/earlier/`, and what you called "not a problem" is remembered. If a plan is under way, the page asks first whether it can be put aside.

### The first run

The page of `/repo-evals-auditor:implement` keeps your plan in a column on the left: empty at first, then steps, substeps and checks that turn green as the work is done. Beside it are three tabs:

- **Audit**: the button to run it, then the summary, the diagram, what was found, the report, what each AI call records and the improvement report.
- **Plan**: the gaps of high and medium priority and your most important AI call are chosen for you, and you can change that. You answer a few questions. Claude writes the plan and draws it on your own systems: where it acts, how a call gets recorded and where you read it, which part each test checks, and how a score comes about. The box for your approval lists what it installs, what an LLM will generate, and which files of your software it touches. Then you approve all of it, ask to be asked before each step, or ask for changes.
- **Data**: the examples, the lists, the recorded calls and the score, for the next steps.

After "Approve, and build all of it" the steps follow each other without a stop. The run waits for you only if a check is not green, if Claude has a question, or if something can only be done by you, such as entering a key. "Stop after this step" is always there, and any step can be undone.

The first step is the setup: OpenTelemetry, and [Arize Phoenix](https://arize.com/docs/phoenix) to look at the recorded calls, in Docker or as a local program, as you choose. You can also keep the tracing you have, or use a Phoenix that already runs. A check turns green only when a command really gave the right result, when you ticked it, or when the data reached the number. The plan is also a list in `.repo-audit/plan.md`.

Each substep is built by a new helper with an empty context, because long conversations make the work worse. It gets the substep, your answers and the results so far, and leaves a short note for the next one. Small substeps in a row share a helper. Your own conversation only coordinates, so it stays short. After you approve the plan, you can type `/clear` once and then "continue the plan": everything is saved. Claude Code does not let a plugin type `/clear` for you.

For a bug that the audit found, the plan can add a test that shows it. That test is marked as expected to fail, so your suite stays green. Fix the bug when you want, remove the mark, run the eval again and compare it with the first score.

The work goes to a new branch, one commit for each part. Nothing is pushed or merged. You can also answer in the chat, for example when Claude Code runs on another machine. If Claude Code was closed, write "continue the audit", or "continue the plan".

It does not yet collect new user interactions on a schedule, compare prompts and models, or send the data to a specialist on another computer.

### Check and improve the data

`/repo-evals-auditor:annotate` opens the Data tab. It has five parts:

- **Check and label**: you read one example at a time and say good, bad or not sure, and what a good answer says. What the LLM said shows only after your own verdict. For the review with somebody who knows the subject, switch to "Specialist" and sit down together.
- **All data**: find, correct or remove any example. You can show only the LLM-generated ones, or only those that no person checked.
- **Add examples**: write one yourself, bring in real interactions or a dataset you have, or let an LLM generate more.
- **To fix**: faults that the script finds, such as personal data or a test question that is also used for tuning.
- **Score**: run the eval again, with a score for each kind of question, the likely range, and how often the grader agrees with the labels.

Lists that an LLM wrote, such as the expected results of a test, are there too. You say right or wrong for each row, and Claude corrects the wrong ones.

It also works without a first run, for one AI call only.

### Add real user interactions

`/repo-evals-auditor:collect` brings them in. Claude writes a script that only reads, and you run it. A random sample and the known failures, such as a thumbs down, are drawn, and you judge them with `annotate`. It is a step of its own because it touches real people's words and your production system. The judging is the same work, so that stays in one place.

## How it works

1. `scan_repo.py` lists candidate files. An architecture agent reads the code and maps the systems.
2. Test, evals and improvement-loop specialists each look for gaps. All agents have read-only tools.
3. `check_findings.py` rejects any finding whose quoted code is not there, or whose "missing" item can be found.
4. A separate reviewer tries to disprove each finding.
5. `guide.py` shows the page and hands Claude one job at a time. It refuses findings that fail the evidence check, a change whose plan you did not approve, and any step out of order. It warns you when a change touched a file the plan did not name. Diffs come from git, and check results from the commands it ran.

A band at the top of the page always says who has the next move: Claude is working (on what, and for how long), or it is your turn. The plan column marks the substep where Claude is. The page only sees the signs that Claude leaves, so after ten silent minutes it says that instead.

The page runs on your computer only (`127.0.0.1`), needs the key in its address, and loads nothing from the internet. It stops after 12 hours unused.

`resume.py` is a hook that runs after `/clear` and after Claude Code shortens a long conversation, and tells Claude that a plan is under way. `plan.py` keeps the plan in the same way as the guide: it refuses a plan with a gap, such as a gap without a step, an install without a version or outside the setup, and any work in a step you did not approve. It also refuses a part that makes data without saying that an LLM generates it, and it does not accept the part until that data is recorded with its label. It also refuses a plan or a commit that changes a file of your software, unless the plan says why your users notice nothing. It can see which file changed, not what the change does, so do review each diff. `diagram.py` checks that the diagrams fit the plan and the map, and that they show every part of your software that is touched. They show what the plan says, not what the code does. `phoenix.py` checks that calls really arrive in Phoenix, and prints which fields they have, never the texts.

While the audit part runs, a hook blocks file edits outside `.repo-audit/`. Shell commands are not blocked, so the audit also compares every file before and after and reports any change. If an audit is interrupted, run `python scripts/audit_session.py finish <repo>`; the block also expires after three hours. After that, keeping to the approved plan is an instruction to Claude, not a technical barrier, so do review each diff.

### Recorded answers

- Claude writes a script that only reads your data. You read it and run it yourself, so the plugin never holds your production keys.
- On import, emails, long numbers and secrets are masked and the raw file is deleted. **Names and addresses are not recognised**: you remove them and confirm it before an example goes into git.
- Cases stay in `.repo-audit/cases/`, outside git. Those older than 30 days are deleted the next time the guide is used, not by a timer.
- Claude does not read cases unless you ask for its suggestions or for a first version of the labels. Examples that it labelled from answers of real users stay out of git until you have read them for names. A hook blocks the plain ways to open them; it cannot catch every shell command. Adding a failed example to the improvement report also shows Claude that case, and approved tuning examples are open to it.
- A test example that you add to the improvement report moves to the tuning side, because it cannot measure its own fix.
- The list of recorded calls goes from Phoenix on your computer to the page. Claude does not see it.
- One case in ten comes back without its label, to see if you agree with yourself.

## Checking the auditor

`pytest tests` checks the scripts. `benchmarks/` holds four small repositories: three with planted gaps and one healthy. Copy a `repo` folder elsewhere, audit the copy so the answers stay hidden, then:

```
python scripts/score_benchmark.py benchmarks/support-bot/expected.json <copy>/.repo-audit/findings.json
```

Matching uses the area, file and keywords, so read the findings as well as the score.

`scripts/find_llm_calls.py` comes from the agentic-architecture-auditor skill. The page uses Google Sans, bundled under the SIL Open Font License (`ui/fonts/OFL.txt`).
