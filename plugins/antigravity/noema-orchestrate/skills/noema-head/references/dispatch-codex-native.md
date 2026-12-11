# Codex native agent dispatch

Use only for the selected Codex native agent route.
Marks show source coverage, not acceptance.
Native acceptance remains unverified.
Source rows give version limits.

| Topic | Support | Sources |
| --- | --- | --- |
| Capability discovery | documented | D1 |
| Skill loading in the child | unknown | none |
| Context inheritance, including forks that inherit the parent conversation | documented | D1 spawn |
| Assignment delivery | documented | D1 spawn/follow-up |
| Task handles | documented | D1 spawn outputs |
| Continuation of an existing agent | documented | D1 continuation |
| Completion notification | documented | D1 spawn/wait |
| Waiting and timeout behavior | documented | D1 wait |
| Cancellation | documented | D1 close/interrupt |
| Permission and sandbox inheritance | documented | D2 |
| Result retrieval | documented | D1 spawn/wait outputs |
| Unsupported behavior | documented | none |

| Source | Material | Version limit | Evidence limit | Accessed |
| --- | --- | --- | --- | --- |
| D1 | [OpenAI Codex native tool schemas](https://github.com/openai/codex/blob/rust-v0.163.0/codex-rs/core/src/tools/handlers/multi_agents_spec.rs): V1/V2 | `rust-v0.163.0` (codex-cli 0.163.0) | Session exposure unproven | 2026-10-18 |
| D2 | [OpenAI Codex child configuration](https://github.com/openai/codex/blob/rust-v0.163.0/codex-rs/core/src/agent/child_config.rs): `prepare_agent_spawn_config`, `apply_spawn_agent_runtime_overrides` | `rust-v0.163.0` only | Source inspection, not a native inheritance probe | 2026-10-18 |

## Capability discovery

```text
INSPECT the live tool catalog and schemas
USE only the exposed surface and its model catalog
```

| Surface | Defined tools |
| --- | --- |
| V1 | `multi_agent_v1.spawn_agent`, `send_input`, `resume_agent`, `wait_agent`, `close_agent` |
| V2 | `spawn_agent`, `send_message`, `followup_task`, `wait_agent`, `interrupt_agent`, `list_agents` |

These do not prove native child tools exist:

- CLI version
- Top-level `codex agents`
- Top-level `resume`
- Top-level `fork`

## Skill loading in the child

Initial and continued `noema-agent` loading from assignments is unknown at 0.163.0.
Structured skill input or parent skill listing alone does not establish child activation.

```text
BEFORE task work:
    REQUIRE noema-agent
BEFORE claiming support:
    OBTAIN native activation evidence
```

## Context inheritance, including forks that inherit the parent conversation

| Surface | History input | Documented property |
| --- | --- | --- |
| V1 | `fork_context: true` | Copies thread history |
| V1 | false/omitted | Uses initial prompt |
| V2 | `fork_turns` | Accepts `"all"` or `"none"`; defaults to `"all"` |

```text
EXPLICITLY SELECT required history
IF fresh-required:
    SELECT no parent history
    EXCLUDE earlier deliberation from the prompt
```

History inheritance does not designate another head.

## Assignment delivery

Retry tuple: `[task ID, unit ID, assignment revision]`.
Spawn schemas have no idempotency-key parameter.
Task names do not guarantee deduplication.

```text
ACTIVATION = "You are an agent. Load noema-agent before acting on this assignment."
DO NOT SUBSTITUTE summaries or path-only instructions
IF agent ID's first assignment:
    IF V2:
        DERIVE required task_name from an injective tuple encoding
        # Example: "a_" + hex_lower(utf8(json_array(tuple, whitespace=none, unicode=literal))).
    SET spawn_agent.message to full current assignment prefixed with ACTIVATION
    CALL spawn_agent
ELSE:
    USE the continuation procedure
BEFORE retrying:
    INSPECT original outcome and notifications against tuple/recorded handle
    IF V2:
        INSPECT list_agents against that tuple and handle
    ELSE IF wait_agent available:
        USE wait_agent with the recorded V1 agent ID
    IF issuance unresolved:
        REPORT uncertainty
        RETAIN ownership without duplicating work
```

## Task handles

| Surface | Returned identity |
| --- | --- |
| V1 | `agent_id` |
| V2 | Canonical `task_name`; optional nickname |

Retain the returned handle.
Bind it to retry tuple and agent identity.
Do not infer its canonical path from requested short names.
Do not treat nicknames as durable handles.

## Continuation of an existing agent

Later assignments include persistent agents' later units and comparison revisions.

| V2 tool | Turn behavior |
| --- | --- |
| `followup_task` | Starts a turn when idle |
| `send_message` | Queues input without starting a turn |

```text
FOR EACH agent ID's later assignment:
    IF handle usable:
        IF live surface is V1:
            IF agent closed:
                CALL resume_agent(id)
            SEND the full incremented assignment through send_input(target, message)
        ELSE:
            SEND the full incremented assignment through V2 followup_task(target, message)
        RECHECK child skill loading
    ELSE:
        REPORT refused/lost handle
        REQUIRE a new agent ID and applicable handoff for replacement
        DO NOT CLAIM continuity
USE only live schema
```

## Completion notification

| Surface | Delivery |
| --- | --- |
| V1 | Final-status notification |
| V2 | Child's final answer and mailbox notifications |

```text
BEFORE processing the packet:
    CORRELATE returned handle and assignment
```
Completion is separate from acceptance.

## Waiting and timeout behavior

| Surface | Wait call | Return |
| --- | --- | --- |
| V1 | `wait_agent(targets, timeout_ms)` | Final statuses; empty status on timeout |
| V2 | `wait_agent(timeout_ms)` | Mailbox activity, timeout, or steered user input summary; no final content |

```text
USE the head skill's "Head loop" for waiting and turn-end decisions
USE live timeout bounds
BEFORE reassignment, including transfer of write paths or exclusive resources:
    WAIT UNTIL notifications or status tools show a later terminal state
```

The end of a wait is not cancellation.

## Cancellation

Both calls return previous status.

| Surface | Call | Effect |
| --- | --- | --- |
| V1 | `close_agent(target)` | Requests shutdown of agent and open descendants |
| V2 | `interrupt_agent(target)` | Interrupts current turn; leaves agent available |

```text
BEFORE reassignment:
    USE the waiting procedure
RECORD unobserved exits and separately running commands
IF exit cannot be established:
    RETAIN ownership
```

A request or previous status does not establish a later terminal state.

## Permission and sandbox inheritance

D2 constructs child configuration from effective parent settings and applies configured role settings.
D2 copies these live settings:

- Approval policy
- Approval reviewer
- CWD
- Permission-profile snapshot

Inspect the session's effective configuration.
D2 does not verify deployed-host enforcement.
Assignment scope and skill separation provide no sandbox or access-control guarantee.

## Result retrieval

| Surface | Result |
| --- | --- |
| V1 | Completed statuses may contain final message |
| V2 | Final answer separate from wait summary |

```text
REQUIRE complete noema-result/1 packet
DO NOT INFER it from status alone
MATCH task, unit, agent, plan revision, and assignment revision
PRESERVE late/partial output separately
BEFORE releasing dependents:
    VERIFY acceptance
```

## Unsupported behavior

```text
REPORT missing native tools, unavailable noema-agent, unsupported history selection, required permission behavior without evidence, or unobservable terminal state
RECORD busy, failed, stalled, and approval-blocked states
DO NOT SWITCH routes silently
DO NOT LAUNCH a top-level CLI session as a substitute child
DO NOT COPY head instructions
DO NOT RELAX restrictions
RESOLVE only within existing authority
IF authority is insufficient:
    REPORT the gap
```

Schemas do not establish native route acceptance.
