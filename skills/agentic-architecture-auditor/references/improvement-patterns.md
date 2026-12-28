# Evaluating and improving LLM systems

Use this when writing each system's `evaluation` and `proposal`. It is a set of things to look for, the change each usually suggests, and what that change costs. It is not a checklist to apply in full: report only what the code in front of you shows, and cite it.

## Contents

- [How to decide](#how-to-decide)
- [Architecture shapes](#architecture-shapes)
- [Findings that suggest simplifying](#findings-that-suggest-simplifying)
- [Findings that suggest restructuring](#findings-that-suggest-restructuring)
- [Findings that suggest extending](#findings-that-suggest-extending)
- [Reliability, safety and operations](#reliability-safety-and-operations)
- [Writing the proposal](#writing-the-proposal)

## How to decide

Start from the task, not from the current design. Ask what the simplest system that could do this job would look like, then compare it with what exists.

1. Could one well-written model call do it? Then that is the target.
2. Are the steps known in advance? Then code should order them (a workflow), and the model fills in each step.
3. Does the path depend on what is discovered along the way, with no fixed number of steps? Then an agent with tools is justified.
4. Does one agent's context or tool list get too large, or do parts of the work run independently? Only then are subagents or several agents justified.

Each step up this ladder buys flexibility and pays in latency, cost, and harder debugging. A system that sits higher than its task needs is a candidate for `simplify`. A system that sits lower and struggles (a giant prompt, brittle branching in prose) is a candidate for `restructure` or `extend`.

Static analysis cannot tell you how well the system performs. Where a recommendation depends on quality, say what to measure first.

## Architecture shapes

Name the shape you see; it tells the reader what trade-offs they already bought.

| Shape | What it is | Good when | Cost |
|---|---|---|---|
| Single call | One prompt, one answer | The task fits in one prompt | Little control over intermediate steps |
| Chain | Fixed sequence of calls, each using the previous output | The task splits into clear stages | Latency adds up; errors propagate |
| Router | A classifier (model or code) picks one of several paths | Inputs fall into distinct kinds needing different handling | A wrong route gives a confidently wrong answer |
| Parallel fan-out | Independent calls run together and are merged | Subtasks do not depend on each other, or several votes improve confidence | More tokens; merging needs care |
| Orchestrator and workers | One model plans and delegates subtasks decided at run time | Subtasks cannot be listed in advance | Harder to predict cost and to debug |
| Generate and check | One call produces, another (or code) evaluates and asks for a retry | Clear acceptance criteria exist | At least double the calls; can loop |
| Agent loop | Model calls tools until it decides it is done | Open-ended tasks in an environment that gives feedback | Unbounded steps unless limited; errors compound |
| Multi-agent | Agents with separate contexts hand off or delegate | Work is broad, separable, and too big for one context | Coordination overhead; several times the tokens; information lost at handoffs |

## Findings that suggest simplifying

| What you see in the code | Candidate change | What it costs |
|---|---|---|
| An agent loop whose steps are the same every run | Replace with a fixed workflow | Loses flexibility for the rare unusual input |
| A model call that only reformats, sorts, counts, does arithmetic, or looks something up | Replace with code | None, if the rule is really fixed |
| A model-based router where the branch is decided by a field, a keyword, or a type | Route in code | Loses handling of ambiguous inputs |
| Two or more calls over the same input producing independent outputs | Merge into one call with a structured output | One prompt does two jobs; tuning one can shift the other |
| A subagent or "manager" layer that only forwards messages | Remove the layer | None |
| Several role-play agents (planner, critic, writer) passing full text to each other without tools or separate information | Collapse into one call, or one call plus a check | May lose quality if the critic step was catching real errors: measure first |
| A classification or triage call whose result is only pasted into the next prompt | Drop it; ask for the label in the final output if needed | Loses the hint, which may have helped |
| A framework used for one simple call | Call the provider SDK directly | Migration work; loses framework integrations |
| A memory or retrieval subsystem that is written to but never read, or always returns everything | Remove it, or replace with a plain window of recent messages | None, if truly unused |
| An MCP server wrapping a single in-process function | Call the function as a normal tool | Loses reuse across clients |

## Findings that suggest restructuring

| What you see | Candidate change | What it costs |
|---|---|---|
| Independent model calls or tool calls awaited one after another | Run them in parallel | Rate limits; harder error handling; no saving in tokens |
| A loop over items calling the model one at a time, in an offline job | Parallelise, or use the provider's batch interface | Batch results arrive later and need collecting |
| One very large prompt covering several distinct kinds of request | Router plus a focused prompt per kind | An extra decision step; misroutes |
| An expensive model used for a simple classification or extraction step | Smaller model for that step | Possible quality drop: test on real inputs |
| Free-text output parsed with regex or string splitting | Structured output with a schema, validated in code | Slightly more constrained output |
| Retrieval that always runs, even when the question does not need it | Make retrieval a tool the model calls, or gate it with a router | The model may skip retrieval when it should not |
| Retrieval results passed in raw and in bulk | Rerank and trim; return ids and snippets, fetch full text on demand | More moving parts |
| Tool results (full API responses, whole files) appended to context unfiltered | Return only the fields needed; paginate; summarise large results | Tool code to write; risk of dropping a needed field |
| Whole conversation or history replayed on every call, growing without limit | Window plus summary; store and load only what is needed | Summaries lose detail |
| A long static prefix (instructions, tool definitions, documents) placed after variable content | Put stable content first and enable prompt caching | None beyond the reordering |
| The same prompt text or model call duplicated in several places | One shared, versioned definition | Refactor work |
| Many overlapping tools with vague descriptions | Fewer, clearer tools; merge near-duplicates; name by intent | Redesign of the tool surface |
| Agent that must both plan long work and execute it in one context that fills up | Orchestrator that delegates bounded subtasks to subagents which return short results | Several times the tokens; coordination bugs |

## Findings that suggest extending

Add a part only when you can point at the problem it fixes in this code.

| What you see | Candidate change | What it costs |
|---|---|---|
| Output has objective acceptance criteria (must parse, compile, pass tests, match a schema) and nothing checks them | Deterministic check with a bounded retry | Extra calls on failure |
| Output quality matters and criteria are judgement-based | A separate evaluator call with explicit criteria and a retry limit | Roughly doubles cost and latency for that step |
| One agent carries more tools than it can choose between reliably, across unrelated domains | Split by domain into subagents, or load tools on demand | Handoff errors; more prompts to maintain |
| Broad research or search done serially by one agent | Parallel subagents, each with its own context, returning condensed findings | High token use; duplicated work without clear task boundaries |
| The agent redoes expensive work it has done before | Cache or persist results; give it a notes or memory tool | Stale data; invalidation rules |
| The agent has to guess at information a simple lookup would give | Add the tool | Another tool to describe and secure |
| Long user-facing generations with no partial output | Streaming | Client changes |

## Reliability, safety and operations

Check these for every system. They rarely change the architecture diagram much, but they are often the highest-priority findings.

- **Stop conditions.** Does every loop have a step limit, a time limit, or a budget? An unbounded tool loop is a high-severity issue.
- **Failure handling.** Retries with backoff on rate limits and transient errors; a timeout on every model and tool call; a defined result when the model returns nothing usable. Retrying a tool with side effects needs idempotency.
- **Fallbacks.** If a fallback model or path exists, is it actually reachable in code?
- **Untrusted input meeting powerful tools.** Trace user text, fetched pages, documents, emails and tool results into prompts. If that same model can send, pay, delete, write or run code, the system needs a boundary: policy checks in code, least-privilege tools, or human approval for irreversible actions. Rules such as amount limits or ownership checks belong in code, not in the prompt.
- **Secrets and data.** Hardcoded keys; personal or sensitive data sent to a provider or written to logs.
- **Validation.** Is model output checked before it is used to drive code, queries or actions?
- **Observability.** Are prompts, tool calls and outputs traced? Is there any eval or regression set? Without these, no architectural change can be verified, so when they are missing this is usually the first recommendation and belongs in `cross_cutting`.
- **Determinism where it matters.** Model name pinned or floating; temperature for extraction or classification; prompts versioned.
- **Cost controls.** Output token limits; context size limits; caching.

## Writing the proposal

- Tie each change to an issue you listed, and each issue to evidence.
- One proposal per system. If two directions are both defensible, propose the simpler one and mention the other in `cons` or `validate`.
- Order by value: safety and correctness first, then cost and latency, then tidiness.
- Say what would make you wrong. If the triage call you want to delete might be improving answers, write that in `validate`.
- When the design is already right, use `keep` and say why. Small fixes that leave the shape alone are issues, not a new architecture.
- Do not recommend a specific vendor, framework or model unless the repository already uses it or the user asked.
