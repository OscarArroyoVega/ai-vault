---
name: agentic-architecture-auditor
description: Audit the LLM and agent architecture of a code repository, or of one folder or service within it. Finds every LLM call, reverse-engineers the harness around it (agents, subagents, tools, prompts, routers, memory, MCP servers, databases, APIs), and produces one self-contained interactive HTML report with a global diagram, a diagram per system with expandable (+) explanations of every component, and a proposed improved architecture with pros and cons. Use this whenever the user wants to map, document, understand, review, audit or improve the AI or agentic systems in a codebase, for example "where do we call LLMs", "map our agents", "diagram the agent architecture", "how does our AI pipeline work", "review our agent design", "should this be multi-agent", "what is our harness doing", even if they never say "audit".
---

# Agentic Architecture Auditor

Reverse-engineer the LLM-powered systems in a repository, document them in an interactive HTML report, and propose better architectures.

The reader of the report is usually an engineer or tech lead who did not write all of this code. They want three things: an accurate map, enough detail to trust it, and recommendations that are honest about trade-offs. Accuracy matters more than coverage. A wrong box in a diagram costs the reader more than a missing one, because they will act on it.

## Ground rules

- **Read, never run.** This is static analysis. Do not execute the application, install its dependencies, or call its models. Running unknown code with live credentials can spend money and cause side effects. If the user wants runtime behaviour (latency, token counts, traces), say that it is outside what this audit measures and list it as a limitation.
- **Do not change the repository's code.** Write outputs to `agentic-audit/` at the repo root, or wherever the user asks, and tell them the folder is there so they can ignore it in version control.
- **Every claim traces to code.** Each component, connection and issue cites `file:lines`. The build script checks that those files and lines exist, and that any `quote` is really there. If something is deduced rather than read, mark it `inferred`; if it cannot be determined, mark it `unknown` and add an open question. Never fill a gap with a plausible guess.
- **A safeguard is not a guarantee.** Finding a check, a limit or a retry shows that it exists, not that it always works. Say something is prevented only after looking for the case that gets past it (step 6).
- **Never copy secret values.** If a key or token is hardcoded, report its location as a security issue and leave the value out. The scanner redacts snippets, and the build script refuses data that looks like a secret.
- **Scope is the AI systems and what they touch.** Describe databases, queues and APIs only where an LLM system reads or writes them. The rest of the application is out of scope unless the user asks.

## Workflow

### 0. Settle the scope

The user may ask for the whole repository or only part of it ("just `services/support`", "only the backend", "the agents package"). For a part, the folder is the scope, but the repository root stays the reference point for everything else:

- Run the scanner on the repo root with `--only <folder>` (repeat it for several folders). Do not point the scanner at the folder itself: paths would then be relative to the folder and the citation check in step 7 would reject them.
- Pass the repo root, not the folder, to `build_report.py --repo`, and write outputs to `agentic-audit/` at the repo root as usual.
- Follow code that leaves the folder only as far as needed to explain the systems inside it: the shared LLM client they call, prompts or tool definitions they import, config they read, and the entry points that trigger them. Cite those files like any other. Do not map systems that live entirely outside the folder.
- Record the boundary in the report: set `meta.scope` (for example "Only `services/support`; shared code it imports was traced, the rest of the repo was not audited"), and add to `wrap_up.not_verified` that callers and systems outside the folder may be missing. Anything the folder depends on but you did not trace becomes an `unknown` component or an open question.
- Title the global diagram's description accordingly, so a reader does not take it for the whole repository.

If the user names something that is not a folder (a service name, a feature), find the folder or folders that hold it first and say which ones you chose.

### 1. Orient

Find the repo root and current commit (`git rev-parse --short HEAD`, if it is a git repo). Skim the README and dependency manifests to learn the languages, services and how things are deployed. This takes a few minutes and makes every later step faster.

### 2. Discover candidates

Run the scanner. It is a wide, cheap regex pass over many SDKs and frameworks:

```bash
python <skill>/scripts/find_llm_calls.py <repo> --out <repo>/agentic-audit/scan.json
# one folder only (see step 0):
python <skill>/scripts/find_llm_calls.py <repo> --only services/support --out <repo>/agentic-audit/scan.json
```

Read the printed summary first (candidate model calls, where signals cluster, top files). Open `scan.json` only for detail.

The scanner finds candidates; it does not understand code. Its number is not the number of model calls, so never report it as one. Open every candidate and record it in `call_sites` (see `references/report-schema.md`): with the `system` it belongs to, or with `skip` and the reason it does not count (an example, a wrapper's own definition, an offline script outside the scope). Add the calls you find yourself. The report shows the count of that list, and the build fails if a candidate is missing from it.

Close the scanner's blind spots before moving on, because a missed system is the most damaging error this audit can make:

- **Wrappers.** Most codebases call the model through one or two helper functions. For each call site, find the enclosing function and search for its callers. Repeat until you reach entry points (HTTP handlers, CLI commands, queue consumers, cron jobs, UI actions).
- **In-house gateways.** Calls may go to an internal proxy URL or client class with no vendor name in it. Search for the base URL, the client class, and the environment variables that configure them.
- **Shared clients outside the scope.** With `--only`, a call made in a shared package is not scanned. Follow the imports.
- **Config-driven agents.** Agents, crews, tools and prompts defined in YAML, JSON or markdown rather than code.
- **Other places.** Notebooks, scripts, infrastructure code, tests that reveal intended behaviour (`--include-tests`), and languages the summary shows few hits for.
- **Zero or few hits** in a repo whose manifests list AI dependencies means the patterns missed something. Search by the dependency names.

### 3. Group call sites into systems

A **system** is one entry point plus everything on the path from it through the model calls to the output. Two call sites belong to the same system when they run as part of the same request or job. They are separate systems when they have different triggers and share only a library.

Classify each system, because the right recommendations depend on it:

| Kind | What decides the next step | Typical shape |
|---|---|---|
| `single_call` | Nothing; one prompt, one answer | Classification, extraction, summarisation |
| `workflow` | Code | Chain, router, parallel fan-out, orchestrator with workers, generate-then-check |
| `agent` | The model, in a loop with tools | Tool-calling loop until the model stops |
| `multi_agent` | Several models that hand off or delegate | Supervisor and subagents, handoffs, crews |

If the repository has many systems, tell the user what you found and audit the important ones in depth rather than all of them thinly. Say which were left out. If you can run subagents, trace systems in parallel, one per system, and have each return its system object in the report schema.

### 4. Trace each system

Read the real code from entry point to output. For each system, establish:

- **Purpose, inputs, outputs**: what triggers it, what it receives, what it returns or changes.
- **Execution flow**: the ordered steps, including branches, loops and anything concurrent.
- **Models**: which, with which parameters, chosen where.
- **Prompts and context**: where the prompt lives, how context is assembled, what grows over time, any caching, trimming or summarising. Summarise prompts; do not paste them.
- **Tools**: each tool's name, what it does, and whether it has side effects. Trace tools to what they touch.
- **Connections**: databases, vector stores, external APIs, MCP servers, queues, other services, and the direction of data.
- **State and memory**: what persists between calls or sessions, and where.
- **Loops**: every place where work repeats. That includes the agent's tool loop, a retry after a failed check, a critic sending work back for revision, a supervisor re-planning after a subagent reports, and polling. For each one, find what repeats, what makes it stop, the step or retry limit (or confirm there is none), and what happens when the limit is hit. Readers care most about the loops, and an unbounded one is usually the most serious finding, so read the loop code itself rather than inferring it from the framework.
- **Error handling**: timeouts, retries, fallbacks, what happens when a tool or the model fails.
- **Validation**: structured outputs, schema checks, guardrails, human approval.
- **Security boundary**: which untrusted text (user input, web pages, documents, tool results) reaches a model that can take actions, and which actions are irreversible.
- **Observability**: tracing, logging of prompts and outputs, evals.

Record `file:lines` as you go. It is much cheaper than finding them again when writing the report.

### 5. Evaluate and propose

Read `references/improvement-patterns.md` now. It lists what to look for and the candidate change for each finding, with its cost.

For each system, pick the **three most important issues** (with evidence and severity); anything smaller becomes a one-line minor issue.

Then state up to three **guarantees**: what this system must always or never do, chosen by what it would cost if it failed. Typical ones: a failed search is never shown as "no results", a person approves every write, a bad model reply never erases the user's data, one request can never spend more than a known amount. For each, say what in the code enforces it, what breaks it, and which test checks it, or `none found`. A test counts only if it would fail when the guarantee fails. An instruction in a prompt enforces nothing. A guarantee that turns out `broken` is also an issue.

Then write **one** proposed architecture:

- Choose a verdict: `keep`, `simplify`, `restructure` or `extend`. `keep` is a real answer and often the right one. Recommending change for its own sake wastes the reader's time and trust.
- Prefer the simplest design that does the job. Remove an agent before adding one. Replace a model call with code when the logic is a rule. Add agents, routers or tools only when you can name the specific problem in this code that they fix.
- Give honest pros **and** cons, up to three each. Every change costs something: latency, complexity, a new failure mode, migration work. A proposal with no cons has not been thought through. Effects on cost, latency or quality are judgements from reading code, not measurements, so word them that way, and put what the team should measure first in `validate`.
- Describe architecture, not patches. No code changes unless the user asks for them.

Put findings that span several systems (no tracing anywhere, the same retry gap in each, duplicated prompts) in `cross_cutting` instead of repeating them.

Then write the closing summary, `wrap_up`, which appears at the end of the report under "In short":

- **What it found**: the systems in plain words, how each runs (calls, tools, loop or not), and the verdicts.
- **Top findings**: the two or three that matter most across the whole repo, most severe first, each with its severity. Say what goes wrong, what it leads to, and what the report proposes. These appear as "Biggest gap" and "Second".
- **Also flagged**: up to four smaller points, one sentence each. Include anything that must happen before the changes above, such as running the evals.
- **Not verified**: short phrases for what static analysis could not confirm, such as token use, latency, truncation rates, answer quality and data retention terms.

Write it for someone who reads nothing else: name the files and functions, and use no labels that only make sense inside the report.

### 6. Challenge what you concluded

Do this before writing the report, for every guarantee and every high-severity issue. Assume your conclusion is wrong and look for the code that shows it. This is still reading, not running.

For a **guarantee**, look for the case that gets past it:

- **Order and timing.** Two requests at once. Is the check made, and the claim taken, before the effect or after it? What is left if the process stops between two writes?
- **Valid but wrong output.** The model returns `{}`, `null`, a missing field, or valid JSON that says something else. A parser accepting it does not mean the data survived.
- **The other branch.** Fallbacks, exceptions, "free text" options, retries, and callers that skip the check.
- **The protection is down.** Redis, the moderation call or the duplicate check fails: does the code stop, or carry on?
- **Empty or failed.** Can the caller tell "nothing found" from "the search broke"?
- **What the person sees.** If a human approves, are the fields that matter on the screen?

Write the case in `breaks_when` and set `status` to `conditional` or `broken`. If nothing breaks it, write what you tried and use `holds`.

For a **high-severity issue**, look for what already handles it: a limit in configuration or in the caller, a check under another name, a comment or decision record that makes it intentional. Write what you checked in `challenge`. If you find it handled, drop the issue or lower its severity.

Both need a `quote`: a few words copied from the line that decides the matter. To claim something is absent, quote the line that lacks it. If you can run subagents, have one that did not trace the system do this step, and give it the claims and files but not your reasoning.

### 7. Write the data and build the report

Write `agentic-audit/report-data.json` following `references/report-schema.md`. `assets/example-report-data.json` is a complete worked example of the shape; its content is fictional, so copy its structure and none of its findings.

Then build:

```bash
python <skill>/scripts/build_report.py <repo>/agentic-audit/report-data.json \
    --repo <repo> --scan <repo>/agentic-audit/scan.json \
    --out <repo>/agentic-audit/agentic-architecture-report.html
```

Always pass `--repo` and `--scan`: they verify every cited file, line and quote, and that every candidate call is explained. Fix all errors and read the warnings; most point at a box with no explanation behind it or a claim with no evidence. When a quote is not found, reopen the code and correct the claim; do not shorten the quote until it matches. Do not edit the HTML template or hand-write the report. The template gives every report the same layout, diagrams, legend and expand buttons, and renders all text safely.

**Keep it short.** The report is diagram-first. Each system shows its diagram, its three main issues, its guarantees, and the proposal (diagram, pros, cons); components and background sit behind + buttons. Write for a reader who looks at the diagram first and reads only what it cannot show:

- Do not restate in text what a diagram already shows (which component calls which, the order of steps, what was added or removed).
- One idea per sentence and no preamble. Name the code (`issue_refund`, `while True`) rather than describing it.
- The build enforces word and item limits (listed in `references/report-schema.md`). When it reports one, cut words; do not split one point into several fields to get around it.

**Diagrams that read well:**

- The layout is automatic, top to bottom, following the edges. Point edges in the direction of the call or the data flow, starting from the entry point.
- Global diagram: one `system` node per system (with `"system": "<id>"` so it is clickable), plus entry points and the shared resources they touch. Put the location in `sublabel`.
- System diagrams: one node per component. Every box should have a component behind it so that clicking opens its explanation.
- Keep a diagram under about 18 nodes and no more than 6 or 7 siblings under one parent. Group similar things into one node ("9 CRUD tools") and list them in that component's details.
- **Draw every loop.** Give every `agent` and `subagent` node a `loop`: `{"until": "no more tool calls", "max": "8 steps"}`, with `"max": "none"` when the code sets no limit. The diagram then draws a loop arrow on the node, labelled with what stops it, and shows "no step limit" in red. The build fails if an agent or subagent has no `loop`. Use `loop` on any other node that repeats too, such as an LLM call retried until its output parses.
- For loops that run between steps (retry after a failed check, revise after a critique, re-plan after a subagent reports), add an edge from the later step back to the step that runs again. Label it with the condition and limit (`invalid: retry, max 2`). Any edge that points back up is drawn as a separate loop around the side, so it never hides behind the forward arrow.
- For an agent and its tools, use one edge with `"dir": "both"`; the agent's `loop` already shows the repetition. Do the same for a supervisor and a subagent that returns its answer, and for reads and writes to the same store, so that only real repetition is drawn as a loop.
- Edge labels say what flows, in a few words. Use `style` to show how: `parallel` for fan-out, `conditional` for branches, `async` for queued work, `data` for reads and writes.
- In the proposed diagram, mark every difference with `status` (`added`, `removed`, `changed`). Keep removed nodes in the diagram so the reader sees what goes away. Rewrite the `sublabel` and `summary` of every `changed` node for the new design; the build warns when the old summary is still there.

If a browser tool is available, open the report once and look at each diagram. Regroup nodes when a diagram is too wide or tangled.

### 8. Hand over

Give the user the path to the report and print the `wrap_up` text, in the same order with the same labels ("What it found", "Biggest gap (high)", "Second (medium)", "Also flagged", "Not verified"). The terminal message and the end of the HTML then say the same thing. Add nothing else beyond one line on anything the build warned about.

## Files in this skill

- `scripts/find_llm_calls.py`: candidate discovery across SDKs, agent frameworks, tools, MCP, prompts, retrieval, reliability and observability signals.
- `scripts/build_report.py`: validates the data, checks citations and quotes against the repo and calls against the scan, builds the HTML.
- `assets/report_template.html`: the self-contained interactive report (no network requests).
- `assets/example-report-data.json`: worked example of the data format.
- `references/report-schema.md`: the data format. Read before writing `report-data.json`.
- `references/improvement-patterns.md`: evaluation checklist and improvement patterns with trade-offs. Read before step 5.
