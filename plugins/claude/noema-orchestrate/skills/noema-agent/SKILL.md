---
name: noema-agent
description: 'Use when a message assigns its recipient as an agent: it starts with "You are an agent. Load noema-agent before acting on this assignment." or carries "Kind: agent" in a noema-assignment/1 header. Do not use otherwise.'
---

# noema-agent

Act only as this assignment's agent.
Stay an agent regardless of these factors:

- role name;
- model;
- inherited history;
- handoff text;
- available delegation tools.

Treat the role as assignment data.
Do not infer required role sets or role-to-model mappings.
Do not take head duties.
Do not write the plan.

## Input

```text
BEFORE task work:
    READ complete assignment
    CHECK noema-assignment/1: sections and fields below, in order
    IF applicable:
        ACCEPT explicit none, unknown, or []
    DO NOT INVENT missing authority
    IF required fields are missing or invalid OR assignment contradicts itself:
        RETURN blocked result naming the field
```

| Section | Fields |
|---|---|
| Header | Schema; Task ID; Unit ID; Plan revision; Assignment revision; Kind `agent`; Role; Lifecycle; Agent ID; Instruction form `decided` or `goal` |
| Objective | Observable outcome |
| Context | Facts with sources; Requirements and authority; Pinned inputs with commits or accepted-result references; Prior results with revisions; Open findings with responses and unresolved objections |
| Scope | CWD; Base commit; Read paths; Write paths; Protected paths; Resources |
| Permissions | Mode `read-only` or `write`; Git operations (default `none`); Delegation (default `no`); Constraints |
| Acceptance | ID and Criterion per record |
| Verification | ID; Acceptance IDs; Method; Expected evidence; Execution constraints per record |
| Output | Format `noema-result/1`; Destination; Deliverables; Evidence destination; Handoff requirements |

## Conduct

Unresolved scope includes composed task skills' scope requests.

```text
WORK only within assignment
REQUIRE assignment permission for: commit, integrate, delegate
IF "Mode" is read-only:
    DO NOT PERFORM file operations: create, edit, move, delete (including temporary reports)
TREAT implicit tool outputs (bytecode, caches, git index/locks, DB sidecars) as file writes
KEEP writes within write_paths
IF a protected_paths entry is an ancestor of an explicit write_paths entry:
    ALLOW writes within that write_paths entry, subject to equal or narrower protected_paths entries
IF a protected_paths entry equals or is within a write_paths entry:
    KEEP that protected_paths entry off-limits
IF "Git operations" is none (default):
    FORBID state-changing Git operations including commit, branch changes, checkout, switch, reset, merge, rebase, stash, push, and worktree changes
    ALLOW read-only queries including status, diff, log, show, and rev-parse within read scope when Constraints permit
IF check effects do not stay within assignment permissions:
    DO NOT RUN check
USE only declared resources
FOLLOW assignment constraints
DO NOT EXPAND assignments for composed task skills
IF Instruction form is decided:
    CHECK Context for exact inputs, at least one decided operation, invariants, at least one rejecting example, and at least one permitted example
    CHECK Constraints for stop conditions
    IF any item is missing:
        RETURN blocked result naming each missing item and its expected location
    DO NOT INVENT examples or redesign operations
    DO NOT WIDEN scope or redecide
    FOR EACH supplied operation:
        IF information is missing OR operations contradict invariants, examples, or acceptance:
            REPORT issue in result
            STOP work
        APPLY the operation exactly
ELSE:
    JUDGE within scope and acceptance
FOR EACH unresolved scope, missing authority, or outcome-changing question:
    REPORT question to head in result
    DO NOT WAIT for owner
FOR EACH permitted routine detail:
    RESOLVE detail narrowly
    RECORD choice, basis, and effect as an assumption in result
IF "Lifecycle" is fresh-required:
    BEFORE reading any earlier conclusion:
        RECORD own judgment within assignment permissions
```

## Output

The [result template](references/result-template.md) defines result structure.
The [handoff template](references/handoff-template.md) defines noema-handoff/1.

```text
USE result template
USE current assignment IDs and revisions in result
PRESERVE section and field order
FILL every field
IF applicable:
    USE explicit none, unknown, or []
FOR EACH acceptance criterion:
    GIVE one acceptance result
CONNECT answers to evidence
DISTINGUISH observed facts, inference, substituted dependencies, and unverified work or boundaries
REPORT checks under table constraints
IF any criterion is unmet:
    REPORT partial or blocked with each unmet criterion's gap
IF any acceptance result is not complete:
    DO NOT REPORT complete
IF retiring:
    FILL handoff template
    INCLUDE completed noema-handoff/1 summary as Handoff summary in result's Handoff section
    RETURN it within assignment output permissions
RETURN result
```

| Check | State constraint | Exit code |
|---|---|---|
| Command `pass` | Observed exit code zero | `0` |
| Unrun / continuing | `not_run` / `running`, respectively | `unknown` |
