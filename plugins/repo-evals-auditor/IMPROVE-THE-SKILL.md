# Improve the skill

What does not work well in this plugin, written down while using it. The next version starts from this list.

**To add something:** write a line under "New, in your own words". It can be short and rough. Or tell Claude in the chat "add this to improve the skill", and Claude writes it here.

**To make the next version:** ask Claude "make the next version from IMPROVE-THE-SKILL.md". Fix the entries, then move each one to "Done" with the version number.

Do not put names, keys, recorded answers or private project details here. This repository can be shared.

## New, in your own words

- (write here)

## To fix

Nothing now.

## Done

### 0.12.0

- **Parts with data were not clear.** A part that asks the person to label or check data said neither where nor how. Now each one has its own colour in the plan, a guide (why, diagram, steps, examples), and a place on the Data tab. The first labels are a beta, and the review by a specialist stays open as a task.
- **The bar at the top hid the step that was really waiting.** It now shows the step of the plan first. Anything else is a second button that begins with "Optional".
- **"Run this script yourself" did not say what to do.** It is now four numbered steps, with the folder, the command, copy buttons and the line that the terminal prints when it worked. The text about real answers shows only if the script reads them.
- **There was no way out when the script failed.** "It failed, or I want a change" is beside the main button, with a box for the error and the words "Nothing is lost".
- **An optional AI call could not be skipped.** There is now "Skip this, I do not need it", and the page says if the plan does not need a call.
- **The script was shown before one real call was tried.** `evaluating.md` now asks for a test against the real output of a command-line program, and for `--settings '{"verbose": false}'` with the `claude` program.
- **The field "A good answer" was not understood.** It now asks a question, and shows an example or a proposal from the plan that the person can use and edit.
