# T3 agent dispatch

Use only for the selected T3 route.
Follow live injected T3 host instructions and tool schemas if they differ from this reference.
Report material differences.

| Topic | Support | Sources |
| --- | --- | --- |
| Capability discovery, assignment delivery, handles | documented | T1, T2 |
| Context inheritance and continuation | documented | T1, T2 |
| Completion, waiting, cancellation, result retrieval | documented | T1, T2 |
| Skill loading in the child | observed for user-installed `noema-agent` on `claudeAgent` | O |
| Permission and sandbox inheritance | full enforcement unknown | T1 runtime modes |
| Deferred loading and pending questions | documented | T1, T2 |

| Source | Material | Inspected |
| --- | --- | --- |
| T1 | T3 MCP tool schemas and descriptions | 2026-12-07 |
| T2 | Injected T3 orchestration guidance | 2026-12-07 |
| O | `claudeAgent` child sessions loaded the user-installed `noema-orchestrate:noema-agent` skill natively | 2026-12-07 |

## Capability discovery

```text
CALL orchestrator_capabilities once per thread before the first delegate_task
REPEAT only on target error or owner-requested provider change
SELECT the T3 target
CHECK live providers, models, options, child-task constraints, and runtime modes
```

Load deferred tools such as `task_cancel`, `t3_thread_*`, and `t3_pending_request` through the active driver.

| Driver | Deferred tool access |
| --- | --- |
| Native SDK, such as `claudeAgent` | Load `mcp__t3-code__*` via native `ToolSearch`, then call the tool directly. |
| ACP, such as Antigravity | Call `tool_search` for schemas, then invoke via `tool_call({ name, arguments })`. Try the direct tool name once if it may have loaded late. |
| Shell ACP fallback | Use only when T3 MCP tools are absent and `T3_ACP_MCP_NODE` is present. |

```sh
ELECTRON_RUN_AS_NODE=1 "$T3_ACP_MCP_NODE" ${T3_ACP_MCP_ENTRYPOINT:+"$T3_ACP_MCP_ENTRYPOINT"} acp-mcp-call orchestrator_capabilities '{}'
```

## Skill loading in the child

`claudeAgent` child sessions loaded the user-installed skill in the 2026-12-07 observation.
If target installation is unconfirmed, include a readable canonical `noema-agent/SKILL.md` path on line 2, immediately after the activation line.
Require the child to load the skill before task work. Verify compliance from the returned `noema-result/1` packet.

## Context inheritance, including forks that inherit the parent conversation

`delegate_task` supplies only the task prompt, without parent history.
Inherited text never designates another head.

```text
IF fresh-required agent's first assignment:
    EXCLUDE earlier deliberation, author's conclusions, and predecessor handoffs
```

## Assignment delivery

| Assignment or head input | `delegate_task` parameter |
| --- | --- |
| `profile.provider` | `target.providerInstanceId` |
| `profile.model` | `target.model` |
| `profile.settings` | `target.options`. Values can be strings or booleans. Omitted same-provider options may inherit. Override or clear inheritance explicitly with the applicable `{}` or `[]` form in the live schema. |
| Unit ID, role, and short summary | `title` as `[<unit_id>] <role>: <short summary>` |
| Unit role | `role` as `implementation`, `research`, `review`, `design`, `test`, or `general`. Use `general` if no value fits. Keep the exact unit `Role` in `noema-assignment/1`. |
| Execution or verification unit | `interactionMode: "default"` to avoid inheriting the parent's plan mode. |
| Checkout | `isolation: "shared"`. Defer `"worktree"` until plan/result contracts define commit and branch handoff. |
| Assignment tuple | `clientRequestId` derived deterministically from `[task ID, unit ID, assignment revision]`. Supported by `delegate_task`, `t3_thread_send`, and `t3_thread_launch`. |

```text
ACTIVATION = "You are an agent. Load noema-agent before acting on this assignment."
DO NOT SUBSTITUTE summaries or path-only instructions
IF any profile setting is an integer OR unsupported by orchestrator_capabilities:
    REPORT the gap
    HOLD dispatch without coercing values
IF assignment changes:
    INCREMENT assignment revision
KEEP clientRequestId stable across delivery retries
IF first assignment to an agent ID:
    SET task to full current assignment prefixed with ACTIVATION
    INCLUDE canonical skill path on line 2 when target installation is unconfirmed
    CALL delegate_task
ELSE:
    USE the continuation procedure
```

Use `t3_thread_launch` only when the owner asks for a new top-level thread. Reuse its `clientRequestId` on delivery retries.

## Task handles

| Field | Meaning |
| --- | --- |
| `taskId` | Delegated work |
| `childThreadId` | Backing conversation |
| `childRunId` | Original run |

Persist each handle under its field name in the run's `handles` in `supervision.json`.
Bind the handles to the agent ID and assignment tuple.
Persist each follow-up's new `taskId` with its own assignment.

## Continuation of an existing agent

```text
FOR EACH review, re-check, or reviewer comparison round:
    IF the owner keeps this persistent agent AND the round needs no independent judgment:
        CONTINUE the agent through the follow-up procedure below
    ELSE:
        ASSIGN a new agent ID
        ADVANCE plan revision when the unit's agent_id changes
        INCLUDE prior findings, responses, and unresolved objections in Context after any required independent initial judgment
        CALL delegate_task
FOR EACH author/worker one-shot fix revision or persistent follow-up, including a kept agent's round:
    IF childThreadId is usable:
        SEND full incremented assignment via t3_thread_send with threadId: childThreadId, mode: "queue", and stable tuple-derived clientRequestId
        RECHECK skill loading
    ELSE:
        APPLY replacement, new agent ID, and handoff rules
```

After original task completion, `t3_thread_send` returns new `taskId`.
Completion notifies the parent.

## Completion notification

Async completion notifies the parent through an active turn where supported or a queued turn otherwise.

```text
USE the head skill's "Head loop" for waiting and turn-end decisions
FOLLOW the running delegate's next
IF only waiting remains:
    END turn
DO NOT POLL the running task with task_status, sleep, watchers, or scheduled wakeups
BEFORE acceptance:
    CORRELATE notification, task, and assignment
```

## Waiting and timeout behavior

| Field/tool | Meaning |
| --- | --- |
| `mode: "wait"` | Blocks until completion, blocking question, or timeout |
| `timeoutMs` | Parent wait budget |
| `waitTimedOut` or `t3_thread_wait` timeout | Child keeps running |

`workState` distinguishes `working`, `waiting_for_children`, and `result_available`.
A completed turn with live nested work is not a completed task.
`hasPendingChildRuns` reports later queued/executing child-thread turns, including after task termination.
Later turns do not reopen the task.

```text
USE the head skill's "Dispatch" for async dispatch decisions
BEFORE reassignment or transferring paths or exclusive resources:
    OBSERVE the relevant run's terminal state
    RESOLVE continuing work
DO NOT REASSIGN on timeout alone
```

## Cancellation

```text
CALL task_cancel with retained taskId for replaced or unneeded work
NEVER CALL t3_thread_interrupt on a childThreadId
BEFORE reassignment:
    USE waiting procedure
RECORD continuing commands and unobserved exits
RETAIN ownership until resolved
```

`task_cancel` stops later pending child turns.
Cancellation requests do not prove exit.
The end of a wait is not cancellation.

## Permission and sandbox inheritance

T1 documents default runtime-mode inheritance.
Confirm effective restrictions for the target when the assignment depends on them.

```text
IF supervised work not requested:
    LEAVE runtimeMode unset
REQUIRE target support for overrides
LIMIT conduct through assignments within effective host restrictions
```

| Mode | Behavior/limit |
| --- | --- |
| Inherited | Steps down to broadest available at target |
| Above parent's | Rejected |
| Narrower | Not a read-only switch; provider permissions may not narrow |
| `approval-required`, `auto-accept-edits` | Usually waits for a person when actions require approval |

## Result retrieval

`summary` includes final results and provider errors. `latestTerminal*` supplies later non-monitor turn results.
Reading the terminal `summary` through `task_status` marks it delivered.

```text
AFTER terminal completion is observed:
    READ summary with task_status if retrieval is needed
    PERSIST summary, available handles, and assignment tuple immediately in supervision.json
REQUIRE full noema-result/1 packet
MATCH task, unit, agent, plan revision, and assignment revision
PERSIST packet, late/partial output, and acceptance decision against the assignment tuple
```

## Unsupported behavior

`t3_pending_request` handles user-input questions only. Report permission approvals through the host's approval flow.

```text
RECORD failures, stalls, pending requests, and approval blocks
IF hasPendingQuestion:
    CALL t3_pending_request with action: "list", threadId: childThreadId
    CALL t3_pending_request with action: "read", threadId: childThreadId, requestId
    IF authorized to answer:
        CALL t3_pending_request with action: "respond", threadId: childThreadId, requestId, answers
CHOOSE response: resolve, cancel, report
IF response is resolve:
    RESOLVE within authority
ELSE IF response is cancel:
    REQUEST cancellation
ELSE:
    REPORT state
DO NOT WAIT silently for a person
REPORT missing tools/skill, lost handles, or required unknown permission behavior
DO NOT SWITCH routes silently
DO NOT COPY head instructions
DO NOT RELAX restrictions
DO NOT TRANSFER live ownership
```
