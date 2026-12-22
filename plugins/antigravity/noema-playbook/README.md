# noema-playbook

`noema-playbook` is a lightweight, cross-harness execution playbook plugin for Claude Code, Codex, and Antigravity (`agy`).

It exposes a single front-door router skill (`noema-playbook`) that classifies a non-trivial engineering request into one of eight focused modes, loads only that mode's playbook on demand, and instructs the agent to track its gates and steps in an explicit checklist.

## Playbooks

| Mode | Boundary | Purpose |
| --- | --- | --- |
| `explain` | Read-only | Trace codebase architecture, control/data flow, and invariants |
| `frame` | Read-only | Clarify vague requests into goals, non-goals, constraints, and done criteria |
| `design` | Read-only | Compare approaches, interfaces, blast radius, and test seams without editing project files |
| `implement` | Workspace edits | Deliver a minimal complete feature or change with verification |
| `bugfix` | Workspace edits | Reproduce first, isolate root cause, apply minimal fix, lock regression test |
| `optimize` | Workspace edits | Measure baseline, profile bottleneck, optimize (narrow or broad), re-measure, verify behavior |
| `refactor` | Workspace edits | Preserve behavior across structural refactors or rule-based migrations |
| `test` | Workspace edits | Add invariant, edge-case, failure-path, or characterization tests without filler |

## Design choices

- **Single skill surface**: One router skill avoids skill-list sprawl and cross-harness frontmatter differences.
- **No host lock-in**: Ships no hooks, scripts, model-routing rules, agent definitions, or forced Git worktree/PR automation.
- **Optional noema composition**: Works standalone, loads `noema-docs` when `.noema-docs.json` exists and `noema-docs` is available, and escalates to `noema-orchestrate` (`noema-head`) only when the owner designates the session as head. The head names a mode for each unit that a mode fits, and the assigned agent follows that mode.
- **Deliberately out of scope**: Diff/PR review (`noema-docs-review`), standalone incident triage, and persistent multi-session work documents (`noema-docs-work`).

## Attribution

Inspired by the front-door router, playbook, and checklist-copying pattern in `cursor/plugins/pstack` (by Lauren Tan, MIT). Designed and written from scratch as a lightweight cross-harness plugin for `noema`.
