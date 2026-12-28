# Report data format

`report-data.json` is one JSON object. `scripts/build_report.py` validates it and embeds it in the HTML template. A complete example is in `assets/example-report-data.json`.

Text fields accept plain text. Wrap code identifiers in backticks to render them as code. In longer fields (`summary`, `purpose`, `details`, `body`, `detail`), a blank line starts a new paragraph and lines starting with `- ` become a bullet list. No HTML or other markdown.

## Contents

- [Top level](#top-level)
- [Call sites](#call-sites)
- [Evidence](#evidence)
- [Diagrams](#diagrams)
- [System](#system)
- [Component](#component)
- [Evaluation](#evaluation)
- [Proposal](#proposal)
- [Cross-cutting and open questions](#cross-cutting-and-open-questions)
- [Closing summary](#closing-summary)
- [Length limits](#length-limits)

## Top level

```json
{
  "meta": {
    "repo": "name of the repository",            // required
    "commit": "short hash",
    "generated_at": "YYYY-MM-DD",
    "method": "Static analysis (code was read, not run)",
    "scope": "what was and was not covered",
    "stats": {"files_with_signals": 30}
  },
  "summary": "What exists, then what to fix first. At most 60 words.",
  "global": { "description": "...", "nodes": [...], "edges": [...] },
  "systems": [ ... ],
  "call_sites": [ ... ],                        // every candidate call, checked
  "cross_cutting": [ ... ],
  "open_questions": [ ... ],
  "wrap_up": { ... }                            // required when there are systems
}
```

If the repository has no LLM code, use `"systems": []`, omit `global`, and explain in `summary` what was searched.

## Call sites

The checked list behind the "model calls" number at the top of the report. A model call is any call to a model: text generation, transcription, speech, embeddings, moderation, images.

```json
"call_sites": [
  {"file": "services/support/agent.py", "line": 13, "system": "support-agent"},
  {"file": "packages/shared/speech.py", "line": 76, "system": ["voice", "support-agent"]},
  {"file": "scripts/bench.py", "line": 36, "skip": "address of a price list, not a call"}
]
```

Give `system` (one id or several) for a real call, or `skip` with the reason it is not counted. List every entry of `call_sites` in `scan.json`, with the same `file` and `line`, plus the calls you found yourself. With `--scan`, the build fails if a candidate is missing.

## Evidence

Anywhere `evidence` appears it is one object or a list of:

```json
{"file": "path/from/repo/root.py", "lines": "40-72", "symbol": "handle_ticket", "note": "the tool loop"}
```

`file` is required and relative to the repo root. `lines` is a number or a range. `symbol` and `note` are optional. With `--repo`, the build fails if the file is missing or the lines are out of range.

`quote` is code copied from those lines, 6 to 160 characters: `{"file": "app/agent.py", "lines": "26", "quote": "while True:"}`. Spacing and line breaks do not matter. With `--repo`, the build fails if the quote is not within 3 lines of the ones cited. It is required on at least one evidence entry of every guarantee and every high-severity issue, and optional elsewhere. Never quote a secret value; quote the part of the line before it.

## Diagrams

Used for `global`, each system's `diagram`, and each proposal's `diagram`.

```json
{
  "nodes": [
    {"id": "loop", "label": "Support agent loop", "type": "agent",
     "sublabel": "claude-sonnet-4-5", "summary": "tooltip text",
     "component": "loop", "system": "support-agent", "status": "changed",
     "loop": {"until": "no more tool calls", "max": "8 steps"}}
  ],
  "edges": [
    {"from": "loop", "to": "lookup_order", "label": "tool call",
     "style": "sync", "dir": "both", "status": "added"}
  ]
}
```

Node fields:

| Field | Notes |
|---|---|
| `id`, `label`, `type` | Required. Keep `label` under about 45 characters. |
| `sublabel` | One short line under the label: model name, path, table. |
| `summary` | Tooltip. |
| `component` | System diagrams: id of the component this box opens. Defaults to the node's own `id`, so give nodes and components the same id where you can. Several nodes may point at one component. |
| `system` | Global diagram: id of the system this box jumps to. Every system needs one. |
| `status` | Proposal diagrams: `added`, `removed`, `changed`, `unchanged`. |
| `loop` | The node repeats. `{"until": "what makes it stop", "max": "the limit in the code, or \"none\""}`, plus an optional `status`. Drawn as a loop arrow on the node's right with both facts; a missing limit shows as "no step limit" in red. **Required on every `agent` and `subagent` node** in system and proposal diagrams, and so is `max`. Keep `until` to a few words. |

Node types:

| Type | Use for |
|---|---|
| `entry` | Trigger: HTTP route, CLI, cron, queue consumer, UI action |
| `output` | Where the result goes |
| `human` | A person: end user, approver, reviewer |
| `system` | A whole LLM system (global diagram) |
| `agent` | Model-driven loop that picks its own next step |
| `subagent` | Agent invoked by another agent |
| `llm` | A single model call with a fixed role |
| `router` | Decision point that picks a branch, by model or by code |
| `tool` | Function the model can call |
| `mcp` | MCP server or client |
| `prompt` | Prompt or context assembly, when it deserves its own box |
| `code` | Deterministic step: parsing, formatting, business logic |
| `service` | Another internal service |
| `guardrail` | Validation, schema check, moderation, policy check |
| `datastore` | Database, file store, cache |
| `vector_store` | Vector index or search index used for retrieval |
| `memory` | Conversation history, checkpoints, agent state |
| `queue` | Queue, background worker, scheduler |
| `api` | External third-party API, including model providers |

Edge fields: `from` and `to` are required node ids in the same diagram. `label` is optional and short. `style` is one of `sync` (default), `async`, `parallel`, `conditional`, `data`. `"dir": "both"` draws arrowheads at both ends; use it for call-and-return pairs such as an agent and its tool. `status` works as for nodes.

Layout is automatic and top to bottom. An edge that points back to an earlier step (a retry, a revision, a re-plan) is drawn as a separate loop around the side, in the loop colour with a ↻ in its label. Label it with the condition and limit, for example `invalid: retry, max 2`. Edges marked `"dir": "both"` are never drawn as loops, so use that for plain call-and-return pairs and two-way data access. A self-edge (`from` = `to`) also works and is drawn like `loop`, using the edge label as the condition, but `loop` on the node is clearer.

## System

```json
{
  "id": "support-agent",                     // required, unique, used in links
  "name": "Support agent",                   // required
  "kind": "single_call | workflow | agent | multi_agent",   // required
  "confidence": "verified | inferred | unknown",
  "one_liner": "What it does, at most 15 words.",          // required
  "purpose": "What it does and why it is this kind of system.",   // required
  "inputs":  [{"name": "...", "description": "...", "source": "where it comes from"}],
  "outputs": [{"name": "...", "description": "...", "destination": "where it goes"}],
  "location": {
    "service": "services/support",
    "entry_points": [ evidence, ... ],
    "files": ["main files, repo-relative"]
  },
  "models": [{"name": "...", "provider": "...", "used_for": "...", "evidence": evidence}],
  "diagram": { nodes, edges },               // required
  "notes": [
    {"title": "State and memory", "summary": "one line", "body": "longer text",
     "confidence": "verified", "evidence": [ ... ]}
  ],
  "components": [ ... ],                     // required, at least one
  "evaluation": { ... },
  "proposal": { ... }                        // required
}
```

The diagram carries the structure: what connects to what and the order of the steps. There are no separate fields for connections or execution flow. Every database, API, MCP server or tool is a box in the diagram with a component behind it, and that component carries the evidence.

`notes` are the expandable "in depth" sections for the system as a whole. Use them for the topics that do not belong to a single component: prompt and context management, state and memory, error handling and stop conditions, security boundary, concurrency, observability. Include a note only when there is something to say; "none found" is worth saying for error handling and observability.

## Component

One per box in the system diagram. This is what opens when the reader clicks a box or its + button.

```json
{
  "id": "issue_refund",                      // required; match the diagram node id
  "name": "issue_refund",                    // required
  "type": "tool",                            // required, a node type
  "confidence": "verified | inferred | unknown",   // required
  "summary": "One line shown while collapsed.",
  "details": "What it does and how, including anything surprising.",
  "inputs": ["..."], "outputs": ["..."], "dependencies": ["..."],
  "evidence": [ ... ]                        // required when confidence is verified
}
```

`verified` means you read the code that does it. `inferred` means deduced from names, config or a partial trace. `unknown` means the implementation is not in the repository or could not be found; say so in `details`.

## Evaluation

```json
{
  "issues": [                                  // the 3 most important, at most
    {"title": "Unbounded loop", "category": "Reliability",
     "severity": "high | medium | low",
     "detail": "what is wrong and what it leads to",
     "challenge": "what you checked to prove this wrong, and what you found",  // required when high
     "evidence": [ ... ]}
  ],
  "guarantees": [                              // the 3 whose failure costs most, at most
    {"claim": "One refund is sent once, even if the request is repeated",
     "status": "holds | conditional | broken",
     "enforced_by": "the code that makes it true, or 'nothing'",
     "breaks_when": "the case that breaks it, or what you tried and found nothing",
     "test": {"file": "tests/test_refunds.py", "lines": "20-31"},              // or "none found"
     "evidence": [ {"file": "...", "lines": "...", "quote": "..."} ]}
  ],
  "minor": ["one line per smaller issue"]
}
```

The report shows `issues` under the diagram, most severe first, then `guarantees`. `minor` sits behind a + button.

Guarantee status: `holds` means you looked for a case that breaks it and found none in the code. `conditional` means it is true except in the case named in `breaks_when`. `broken` means an ordinary run can break it; list it as an issue too. `test` must cite a test that would fail if the guarantee failed.

Severity: `high` can cause harm, data loss, runaway cost or wrong actions; `medium` hurts quality, cost or maintainability in normal use; `low` is polish.

## Proposal

```json
{
  "verdict": "keep | simplify | restructure | extend",   // required
  "title": "Short name for the proposed design",
  "summary": "What to do, at most 40 words.",   // required
  "priority": "P1 | P2 | P3",
  "effort": "S | M | L",
  "diagram": { nodes, edges with status },
  "pros": ["up to 3"],
  "cons": ["up to 3"],
  "validate": "What to measure or test before adopting this."
}
```

For any verdict other than `keep`, `pros`, `cons` and `diagram` are required, and the diagram must mark what differs; the marked diagram is the list of changes. Mention effects on cost, latency or quality in pros and cons. For `keep`, a `summary` explaining why the current design is right is enough; small fixes that do not change the architecture go in the summary or as issues.

Verdicts: `simplify` removes parts; `restructure` rearranges or replaces them; `extend` adds parts. Pick the one that describes the main effect.

Priority: `P1` fixes a high-severity issue or is cheap with a large payoff; `P2` is worth planning; `P3` is optional. Effort: `S` hours to a day or two, `M` up to about two weeks, `L` more.

## Cross-cutting and open questions

```json
"cross_cutting": [
  {"title": "No tracing anywhere", "priority": "P1", "systems": ["support-agent", "docs-assistant"],
   "detail": "...", "evidence": [ ... ]}
],
"open_questions": [
  "Plain question the code could not answer.",
  {"question": "With a pointer to where it arose.", "evidence": evidence}
]
```

## Closing summary

Shown at the end of the report as "In short", with a button that copies it as plain text. Claude prints the same text in the terminal when the run ends.

```json
"wrap_up": {
  "found": "What exists, how each system runs, and the verdicts.",
  "top": [
    {"severity": "high", "system": "support-agent",
     "text": "What goes wrong, what it leads to, and what the report proposes."},
    {"severity": "medium", "text": "..."}
  ],
  "also": ["One sentence per smaller point."],
  "not_verified": ["token use per call", "latency", "data retention terms"]
}
```

`top` items are labelled "Biggest gap", "Second" and "Third" in order, followed by the severity. Set `label` to override the wording. `system` adds a link to that system's section. `not_verified` holds short phrases that are joined into one sentence, and it replaces the older `meta.limitations`.

## Length limits

The build fails when a field or list goes over its limit. Words are counted by spaces.

| Field | Limit |
|---|---|
| `summary` | 60 words |
| `global.description` | 30 words |
| system `one_liner` | 15 words, required |
| system `purpose` | 60 words |
| `inputs`, `outputs` | 4 items each; `description` 12 words |
| `notes` | 4 items; `summary` 15 words, `body` 70 words |
| component `summary` / `details` | 15 / 70 words |
| `evaluation.issues` | 3 items; `title` 8 words, `detail` 40 words |
| `evaluation.minor` | 5 items, 20 words each |
| issue `challenge` | 30 words |
| `evaluation.guarantees` | 3 items; `claim` 20 words, `enforced_by` 20, `breaks_when` 30 |
| `call_sites` `skip` | 12 words |
| proposal `title` / `summary` | 10 / 40 words |
| `pros`, `cons` | 3 items each, 15 words each |
| `validate` | 30 words |
| `cross_cutting` | 4 items; `title` 10 words, `detail` 50 words |
| `open_questions` | 5 items, 25 words each |
| `wrap_up.found` | 60 words |
| `wrap_up.top` | 3 items, 70 words each |
| `wrap_up.also` | 4 items, 25 words each |
| `wrap_up.not_verified` | 8 items, 10 words each |

Older fields (`connections`, `flow`, `evaluation.strengths`, proposal `changes` and `impact`) are no longer shown; the build warns if they are present.
