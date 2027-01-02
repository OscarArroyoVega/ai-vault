# Improve the skill

What does not work well in this plugin, written down while using it. The next version starts from this list.

**To add something:** write a line under "New, in your own words". It can be short and rough. Or tell Claude in the chat "add this to improve the skill", and Claude writes it here.

**To make the next version:** ask Claude "make the next version from IMPROVE-THE-SKILL.md". Fix the entries, then move each one to "Done" with the version number.

Do not put names, keys, recorded answers or private project details here. This repository can be shared.

## New, in your own words

- (write here)

## To fix

- **Labelling stops while a collect script waits.** Between "Collect real answers" and running the script, "Check and label" shows only the script, so the other examples of that AI call cannot be judged.

## Done

### 0.13.0

- **The first run stopped too often and needed people before anything worked.** `implement` is now the full first run: the audit if there is none, a few questions, one approval, then every step by itself. It stops only for a question, a check that is not green, or something only the person can do.
- **It was not clear which data an LLM made.** Every example says who wrote it (this never changes) and who checked it last. It is on the page, in each line in git, in `DATASET.md`, in the plan and beside each score. "Beta" is gone: it said neither.
- **Scores of generated and real questions could be mixed up.** Each kind has its own score now.
- **Checking and growing the data had no place of its own.** The skill `annotate` replaces `evaluate`: check, correct, label, add examples, review with a specialist, score again. The skill `collect` brings in real user interactions.
- **Generated questions can be copies of each other.** A generated dataset with faults is refused, with the reason, and can be written again with `--replace`. What a person checked is never replaced.

### 0.12.0

- **Parts with data were not clear.** A part that asks the person to label or check data said neither where nor how. Now each one has its own colour in the plan, a guide (why, diagram, steps, examples), and a place on the Data tab. The first labels are a beta, and the review by a specialist stays open as a task.
- **The bar at the top hid the step that was really waiting.** It now shows the step of the plan first. Anything else is a second button that begins with "Optional".
- **"Run this script yourself" did not say what to do.** It is now four numbered steps, with the folder, the command, copy buttons and the line that the terminal prints when it worked. The text about real answers shows only if the script reads them.
- **There was no way out when the script failed.** "It failed, or I want a change" is beside the main button, with a box for the error and the words "Nothing is lost".
- **An optional AI call could not be skipped.** There is now "Skip this, I do not need it", and the page says if the plan does not need a call.
- **The script was shown before one real call was tried.** `evaluating.md` now asks for a test against the real output of a command-line program, and for `--settings '{"verbose": false}'` with the `claude` program.
- **The field "A good answer" was not understood.** It now asks a question, and shows an example or a proposal from the plan that the person can use and edit.
