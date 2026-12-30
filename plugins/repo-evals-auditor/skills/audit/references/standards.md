# Audit standards

## Contents
- Finding format
- Severity
- Test, eval or guardrail
- Tests
- Evals and datasets
- Feedback, tuning and RL

## Finding format

```json
{
  "id": "refund-window-untested",
  "area": "test",
  "severity": "high",
  "title": "Refund amounts have no tests",
  "why": "What can go wrong and who it affects, in one or two sentences.",
  "action": "The first concrete step, naming the cases to cover.",
  "fix": "Test the refund amount for full, partial and used orders",
  "evidence": [{"file": "app/refunds.py", "line": 7, "quote": "exact text from that line"}],
  "absent": [{"what": "a test of calculate_refund", "pattern": "calculate_refund", "paths": "^tests/"}],
  "now": ["A customer asks for a refund", "The amount is computed wrong", "They are paid twice"],
  "after": ["A customer asks for a refund", "Tests cover the amount", "They are paid the right sum"],
  "choice": {"question": "Refund a partly used order?", "recommended": 0, "options": [
    {"label": "Pay the unused part", "effect": "Fair, but needs usage data."},
    {"label": "Refuse", "effect": "Simple, and some customers will complain."}]}
}
```

- `area` says where the finding goes. A gap in how the software is checked: `test`, `eval`, `dataset`, `observability` or `feedback`. Something about the software itself: `bug` (it does something wrong today), `guardrail` (a serious failure is not stopped), `rl` (a reward or ranking that favours bad results) or `other`. Gaps can be closed by a plan. The second kind goes to the improvement report, and nobody changes it here.
- Ask of each finding: would closing it change what users get? Then it is not a gap. A new feedback button, for example, is `other`; storing the feedback that already comes in is `feedback`.
- Broken code that also has no test is one finding, a `bug`. Code that works and has no test is a `test`.
- `quote` is copied exactly from one line. `line` is that line's number.
- `absent` is required when a whole thing is missing, such as a test, eval or log. For a weakness in something that exists, quote it instead. `what` names the missing thing in plain words. `pattern` and `paths` are regular expressions; `pattern` ignores case; an empty `paths` searches every file. Choose a search that would find the thing if it existed; `paths` must match at least one file.
- `fix` is the action in one short phrase of at most 90 characters. It stands beside the title in the index.
- `now` and `after` are drawn as two small flow diagrams, so give both: 2 to 5 steps of at most 90 characters, for one realistic case, in words the product's owner uses. Check that this case really happens with the code and data in the repository; a plausible example can still be false. The last step of `now` is the harm; the last step of `after` is the good result.
- `choice` only when the fix depends on a decision that belongs to the owner, such as product behaviour, cost or risk. Never for something the code or good practice settles.

## Severity

- **high**: a realistic input can lose money or data, expose something private, take a harmful action, or make the team trust a score that is wrong.
- **medium**: users would get wrong results, or the team cannot tell whether a change made the main feature better or worse.
- **low**: worth doing, nothing depends on it soon.

For a missing test, rate the harm if that behaviour broke, and only if the code is reachable today. A sound eval that is merely small or narrow is low, unless the scan shows most cases are near-duplicates or overlap with tuning data. A training reward that favours bad outputs is high; a score or ranking that only steers the team's later work is medium. Judge a bypassed check by what still stands behind it.

Judge by what this code does today, not by what it may become. If unsure between two, choose the lower.

A repository often records its own gaps in a roadmap, plans or ADRs. Read those before reporting. If a gap is already recorded, say so in `why` and quote it, and report it only if it is still open in the code and matters more than its place in the plan suggests, or the plan misses something. A gap accepted on purpose with a stated reason is not a finding unless the reason no longer holds. Documents can be out of date: check claims against the code.

## Test, eval or guardrail

- The same input must always give the same result: **test**.
- Quality varies between runs or needs judgment: **eval**.
- A clear, serious failure must be stopped while it happens: **guardrail**, enforced in code. A prompt instruction is not a guardrail.

## Tests

- Rank by likely harm, not coverage: money, access, data loss, parsing of model output, then branching rules.
- Prefer many fast unit tests, fewer integration tests, very few end-to-end tests. Test observable behaviour.
- Ordinary code around a model call (parsing, tool functions, retries) needs tests with a fake model, not evals.
- Do not report wiring, configuration, constants or trivial wrappers. Do not report a module whose behaviour is already covered through another test.
- If the code is wrong, report a `bug` with an input that shows it. Do not suggest a test that locks in a bug.

## Evals and datasets

- Start from 20 to 50 cases taken from real failures. Read about 30 real outputs before writing graders.
- Prefer code checks, then comparison with a reference, then an LLM judge. Use pass or fail for one narrow question at a time.
- An LLM judge needs human labels to be trusted: roughly 100 to 200, with at least 50 passes and 50 fails, and agreement measured on held-out ones.
- Cases used in the prompt or for tuning cannot also measure the result. Search the prompt for the key phrase of each held-out case; the scan compares data files only. Overlap between a dataset and results computed from it is expected and proves nothing.
- Include cases where the behaviour should not happen.
- Grade the result. Grade the path only when a step is mandatory, such as asking for approval.
- Few users and no traffic yet: a small hand-made set is enough. Do not ask for production monitoring.

## Feedback, tuning and RL

Rungs, cheapest first. Recommend the lowest that fits, and only call a higher one missing if the lower ones are in place and have stopped helping.

1. Fix prompts, tools and context by hand
2. Automatic prompt optimization against a trusted eval
3. Store user feedback with the trace it is about, and turn it into eval cases
4. Supervised fine-tuning
5. Preference tuning: DPO needs pairs, KTO needs single good or bad labels
6. RL with a reward that code can verify, such as GRPO

- Feedback without the input, output and version it refers to cannot be used.
- User approval is a signal for what to review. Used directly as a reward, it can teach a model to please or manipulate.
- A reward must measure the real task. Rewards for format, length or keywords alone will be gamed.
- Training data and scoring data must be separate.
- Code that ranks or retires sources, queries or items from past results is a reward too. Check what it counts as success, and whether age or volume alone moves the score.
- The absence of RL is never a finding.
