---
name: noema-playbook
description: Route a non-trivial engineering task to one of eight playbooks (explain, frame, design, implement, bugfix, optimize, refactor, or test) and track its gates and steps. Skip for one-sentence diffs or diff review.
---

# noema-playbook

Select and load one playbook for the current phase. Track its gates and steps in a checklist. Satisfy every gate before closing.

```text
KEEP one active mode per phase
READ only the references/<mode>.md files that the current phase or a head's units need
DO NOT create git worktrees or open pull requests unless the owner asks or project instructions require it
FOLLOW project, owner, and host restrictions first
```

## Modes

| Mode | Playbook | Trigger | Write boundary | Primary gate |
| --- | --- | --- | --- | --- |
| `explain` | [references/explain.md](references/explain.md) | Explain structure, execution path, or data flow | `read-only` | Every claim cites inspected files and symbols |
| `frame` | [references/frame.md](references/frame.md) | Clarify vague goals, scope, constraints, or done criteria | `read-only` | Output Goals, Non-goals, Invariants, and Done criteria before coding |
| `design` | [references/design.md](references/design.md) | Propose or compare architectures and interfaces without editing | `read-only` | Compare concrete options, blast radius, and test seam |
| `implement` | [references/implement.md](references/implement.md) | Build a new feature or concrete behavior change | `workspace-edits` | Smallest complete change verified by targeted checks |
| `bugfix` | [references/bugfix.md](references/bugfix.md) | Fix broken or unexpected behavior | `workspace-edits` | Reproduce before editing; fix root cause; verify failing-then-passing regression test |
| `optimize` | [references/optimize.md](references/optimize.md) | Improve speed, latency, memory, or resource use (targeted or broad) | `workspace-edits` | Record repeatable before/after measurements against variance and preserve behavior |
| `refactor` | [references/refactor.md](references/refactor.md) | Restructure modules or run a rule-based API/version migration | `workspace-edits` | Lock behavior baseline first; verify migration completeness |
| `test` | [references/test.md](references/test.md) | Strengthen tests or lock behavior without fixing a reported bug | `workspace-edits` | Every test names a real promise and a defect that makes it fail |

## Mode tie-breakers

| Case | Decision |
| --- | --- |
| A `noema-assignment/1` packet names a mode in `Requirements and authority` | Use that mode, also when `Instruction form` is `decided`. Keep the packet's operations, scope, and permissions. Skip each step that would decide them again, and give the reason. |
| The change fits in one sentence, a `noema-assignment/1` packet has `Instruction form: decided` and names no mode, or no mode fits (for example, diff review or standalone incident triage) | Proceed without a playbook, or use a specialized skill such as `noema-docs-review` if available. |
| Persistent multi-session Plans, Work documents, or handoffs | Use `noema-docs-work` when available. |
| The request could mean `design` or `implement` | Ask one concise question before editing files. An assigned `noema-agent` returns the question in its result. |
| Compound request, for example `frame` then `design` then `implement` | Run the current phase first. Continue only if the request already authorized the next phase. Otherwise report and stop. |
| `explain` or `design` | Use `explain` to trace existing code. Use `design` to decide how to change or build. |
| `frame` or `design` | Use `frame` when goals, scope, or acceptance criteria are unclear. Use `design` to compare technical approaches to clear goals. |
| `optimize` or `refactor` | Use `optimize` for any performance goal, narrow or broad. Use `refactor` for structural work or rule-based API/version migration without a performance target. |
| `bugfix` or `test` | Use `bugfix` to fix broken behavior. Use `test` to add invariant, edge-case, or characterization coverage without a reported defect. |

## Router procedure

```text
IF an assignment packet names a mode:
    SELECT that mode
ELSE IF the task is a trivial one-sentence diff OR no mode fits:
    PROCEED without a playbook
    STOP this skill
ELSE:
    CLASSIFY the request into one mode from the table above
IF read-only vs edit intent is ambiguous AND changes the outcome:
    IF this session is an assigned agent:
        RETURN the ambiguity in the result packet
        STOP
    ASK one concise clarifying question
    STOP until answered
RESOLVE references/<mode>.md relative to this skill directory
READ only references/<mode>.md
BEFORE creating any checklist:
    APPLY "Write boundary"
CREATE a checklist: every numbered item from "## Steps", one final "Verify all mode gates" item
KEEP every bullet from "## Gates" active as a non-skippable check
IF the host provides a task or todo tracker:
    USE the host tracker
ELSE:
    KEEP the checklist in conversation memory, or in scratch storage if "Write boundary" allows it
    BEFORE finishing:
        REMOVE any checklist file
FOR EACH step in order:
    IF a step genuinely does not apply:
        MARK it skipped WITH a one-line reason
    ELSE:
        EXECUTE the step
VERIFY every bullet in "## Gates" is satisfied # a step can be skipped with a reason; a gate cannot
IF the request explicitly authorized a follow-up phase:
    TRANSITION to that next mode by repeating from RESOLVE references/<mode>.md
ELSE:
    REPORT and STOP
AFTER the owner approves more work in a later message:
    REPEAT this procedure from its first line for the approved work # for example, implement after an approved design
```

## Write boundary

Project files are the code, documents, and other content that the repository keeps. Working files are checklists, report files, and the files that `noema-head` keeps in its plan directory.

```text
IF the mode is read-only:
    DO NOT edit project files
    DO NOT run mutating git commands
    IF this session is an assigned agent with Mode read-only:
        DO NOT write any file
    ELSE:
        WRITE only working files
        KEEP noema-head files in the plan directory that noema-head defines
        KEEP other working files in scratch storage outside the repository
IF the mode is workspace-edits:
    KEEP checklist files outside the repository
```

## Optional noema composition

```text
IF .noema-docs.json exists at the repository root AND the noema-docs skill is available:
    LOAD the noema-docs skill
    FOLLOW its procedures at the moments named in the playbook
    BEFORE reading code:
        RUN list or show
    BEFORE edits:
        RUN impact
    AFTER each edit, including each spec update:
        RUN lint
ELSE:
    GATHER contract and blast-radius evidence directly from code, tests, and git history

IF the owner explicitly designated this session as head AND noema-head is available:
    ESCALATE planning and dispatch to noema-head
    USE the selected mode for the head's own phase
    IF units do the work of a step or gate:
        USE their accepted results as its evidence
    FOR EACH unit that a mode fits:
        SELECT the mode from "Modes" and "Mode tie-breakers"
        READ only "## Gates" in that mode's file
        RECORD the mode and gates where noema-head states
ELSE IF the task divides into independent parallel units with disjoint write paths:
    IF this session is an assigned agent:
        DO NOT escalate
        STAY within the assignment or report proposed splits in the result
    ELSE:
        EXECUTE sequentially OR propose the split and ask the owner whether to designate head
```

## Final report

```text
IF this session is an assigned noema-agent OR another fixed output schema is required:
    EMIT strictly that schema
    IF the schema is noema-result/1:
        START with "# Result" on the first non-empty line
    DO NOT add extra prose or headings
    PLACE the mode, gate evidence, checks, and skipped-step reasons in its fields: Answer, Evidence, Checks, Changes
ELSE:
    LEAD with the outcome and the active mode
    SUMMARIZE gate satisfaction, completed steps, and each skipped step with its reason
    SEPARATE verified facts from inference
    LIST checks run and anything that remains unverified
```
