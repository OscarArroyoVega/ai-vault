---
name: collect
description: Brings real user interactions into a repository's eval datasets. Claude writes a script that only reads the recorded calls (from Phoenix, logs or a database), the person runs it, personal data is masked, a random sample and the known failures are drawn, and people then judge them with the annotate skill. Also brings in a dataset the project already has. Use when someone wants to add production data, real user questions, user feedback or traces to an eval dataset, grow a dataset from use, or import existing examples.
---

# Add real user interactions

Only real use shows how good the answers are. This skill brings it into the dataset. The judging is the same as for any other example, so it happens in the [annotate skill](../annotate/SKILL.md), on the same page. The two together are a loop: collect, judge, score, improve, collect again.

It is a skill of its own because its risks are different: it touches real people's words and the production system.

## Rules

- **You never see the answers, and never hold the keys.** You write a script that only reads. The person reads it and runs it in their own terminal. Never run it yourself, and never open what it writes.
- **No picking.** Take a whole period. The script of the plugin draws the sample by lot; choosing by quality or topic makes the score wrong. Known failures, such as a thumbs down, are kept apart and get their own score.
- **Real means real.** `"source": "production"` is only for what real users did. The owner's own tests, demo calls and questions that an LLM wrote are not that. If you cannot tell them apart, ask the person; if that is not possible, say it in the description of the script.
- **Personal data.** Leave out names, emails and account IDs. Ask, if the project does not say it, whether its users were told that their questions may be used this way. That is the person's decision; you only make sure that it is made.
- The rules of the annotate skill hold here too.

## Steps

`<guide>` is `python ${CLAUDE_PLUGIN_ROOT}/scripts/guide.py`, and `<repo>` is the repository root. How `next` and `answer` work is under "The site" in [the audit skill](../audit/SKILL.md).

1. Run `<guide> open <repo> --data` and give the person the address. If the page has no AI call yet, do "One AI call, without a first run" of the annotate skill first.
2. Look at what is recorded (`.repo-audit/observe.json`). If questions and answers are not kept, or nobody has used the software since recording began, say so now. There is nothing to collect then: say what has to be recorded, or when to come back.
3. The person presses "Collect real answers" under **Add examples**, and can name a period or a kind of case. If they already said it in the chat, record it for them: `<guide> answer <repo> '{"feature": "<id>", "act": "collect", "from": "production", "note": "<their words>"}'`. For a dataset that the project already has, it is `"from": "existing"`, with the place in the note. If the dataset has not been started, they first say what a good answer is: `"act": "start"` with `"good": "<their words>"` in the same line.
4. `<guide> next <repo>` prints the job `collect`. Write and show the script as under "`collect`" in [evaluating.md](../audit/references/evaluating.md).
5. The person runs it. The answers then wait under **Check and label**, and the page deletes the raw file. Go on with the jobs of the annotate skill, on the same `next`.

## After that

- Say how many came in and how many wait to be judged. They have no label until a person gives one. You may label a first version only if the person asks for it on the page, and such examples stay out of git until somebody has read them for names.
- Once real questions are judged, run the eval again. Their score stands beside the one of the generated questions. If the two are far apart, the generated questions are not like real use: say so, and trust the real ones.
- An answer that users complained about is worth more than ten ordinary ones. Once it is judged, it stays in the dataset, so that the same fault is noticed if it comes back.
- Suggest when to do it again, for example every month or after a change of the prompt or model. Do not set up anything that runs by itself unless they ask.
