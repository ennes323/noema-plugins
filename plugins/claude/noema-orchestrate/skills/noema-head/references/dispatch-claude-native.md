# Claude Code subagent dispatch

Use this reference only for the selected Claude Code subagent route.
Topic marks show source coverage, not acceptance.
Native acceptance remains unverified.
Source rows give version limits.

| Topic | Support | Sources |
| --- | --- | --- |
| Capability discovery | documented | C1, C2 |
| Skill loading in the child; Permission and sandbox inheritance | unknown | none |
| Context inheritance, including forks that inherit the parent conversation | documented | C1 startup/fork |
| Assignment delivery | documented | C2 AgentInput; C1 resume |
| Task handles | documented | C1 resume; C2 events |
| Continuation of an existing agent | documented | C1 resume |
| Completion notification | documented | C1 foreground/background |
| Waiting and timeout behavior; Result retrieval | documented | C1 foreground/background; C2 TaskOutput |
| Cancellation | documented | C2 TaskStopInput; C1 resume |
| Unsupported behavior | documented | none |

| Source | Material | Version limit | Evidence limit | Accessed |
| --- | --- | --- | --- | --- |
| C1 | [Claude Code subagents](https://code.claude.com/docs/en/sub-agents): “What loads at startup”, “Fork the current conversation”, “Resume subagents”, “Run subagents in foreground or background” | Living documentation read for 2.1.302; fork interactive default ≥2.1.232; `/subtask` ≥2.1.212 | No pinned 2.1.302 transcript | 2026-10-18 |
| C2 | [Agent SDK TypeScript reference](https://code.claude.com/docs/en/agent-sdk/typescript): Agent, TaskOutput, TaskStop, task events | Living schemas; `TaskOutput` removed in Claude Code 2.1.277 | SDK events do not establish CLI availability | 2026-10-18 |

## Capability discovery

Inside T3 Code, call native `Agent` only in the foreground with `run_in_background: false`. Use the `t3` route's `delegate_task` for background delegation.

```text
BEFORE use:
    RECHECK exposed tools
INSPECT the current Agent schema and subagent types
BEFORE dispatch:
    CHECK selected type, model, and required supervision tools
DO NOT ADD configuration or agent files to repair an unavailable route
```

Agent documents these inputs:

- `subagent_type`
- `model`
- `name`
- `run_in_background`

Fork mode removes `run_in_background`.

## Skill loading in the child

Naming `noema-agent` in assignments has no established loading evidence on this target.
Installation or listing alone is insufficient.

```text
BEFORE task work:
    REQUIRE child loading of noema-agent
BEFORE claiming support:
    CONFIRM initial and continued native activation
```

## Context inheritance, including forks that inherit the parent conversation

| Subagent | Inheritance |
| --- | --- |
| Non-fork | No conversation history |
| `subagent_type: "fork"` | Conversation, system prompt, tools, model |

```text
IF fresh-required:
    DO NOT USE subagent_type: "fork" or parent-history inheritance
IF comparison revision:
    REUSE that agent
ELSE IF fresh-required:
    START a fresh subagent for its new agent ID
TREAT inherited head text as context
```

The recipient remains an agent.

## Assignment delivery

The head's retry tuple is `[task ID, unit ID, assignment revision]`.
`AgentInput` has no idempotency-key parameter.

```text
ACTIVATION = "You are an agent. Load noema-agent before acting on this assignment."
KEEP concrete roles in assignments
DO NOT SUBSTITUTE summaries or path-only instructions
IF first assignment to a new agent ID:
    SET Agent.prompt to full current assignment prefixed with ACTIVATION
    SUPPLY description separately
    CALL Agent
ELSE:
    USE the continuation procedure
BEFORE retrying:
    INSPECT original outcome, completion messages, and /tasks for the tuple's existing run
    IF found:
        RECOVER its handle instead of spawning a duplicate
    ELSE IF issuance remains uncertain:
        REPORT uncertainty
        RETAIN ownership of paths and resources
```

## Task handles

| Handle | Meaning |
| --- | --- |
| Returned agent ID | Instance; Explore and Plan return no resumable ID |
| Task/output handles | Task/output identity |

Retain handles separately.
Bind handles to the retry tuple and agent ID.
Do not use reusable type names as instance identity.

## Continuation of an existing agent

Later assignments include a persistent agent's later unit and a comparison revision.
`SendMessage` resumes completed subagents with their history.

```text
FOR EACH later assignment to an agent ID:
    IF its handle is not usable:
        REPORT a missing/refused handle as a continuity gap
        REQUIRE replacement with a new agent ID and applicable handoff
    ELSE IF comparison revision AND the agent has not returned its independent judgment:
        DO NOT SEND
    ELSE:
        SEND the complete incremented assignment through SendMessage(to: retained agent ID, exposed message field)
        RECHECK child skill availability
```

## Completion notification

Background results arrive as later completion notifications.
Correlate each notification to its run and assignment.
A notification establishes neither acceptance nor success of unrun checks.

## Waiting and timeout behavior

| Delegation | Behavior |
| --- | --- |
| Foreground | Blocks |
| Background | Permits other work |

```text
USE the head skill's "Head loop" for waiting and turn-end decisions
OBSERVE progress through notifications and /tasks
DO NOT PRESCRIBE removed TaskOutput
DO NOT INVENT wait timeout parameters
BEFORE reassignment, including transfer of write paths or exclusive resources:
    WAIT UNTIL the previous run's terminal state is observed
```
The end of a wait is not cancellation.

## Cancellation

```text
IF background task:
    USE exposed TaskStop(task_id: ...)
BEFORE reassignment:
    USE the waiting procedure
RECORD unobserved exits and continuing commands in the head's supervision record
IF checking state:
    DO NOT RESUME cancelled runs accidentally
```

A stop request alone does not prove exit.
## Permission and sandbox inheritance

Full effective sandbox inheritance at 2.1.302 is unknown.
C1 permission-mode inheritance and overrides do not establish all filesystem/network boundaries.
Inspect effective host restrictions.
Report missing evidence.
Assignment permissions and skill separation are instructions, not access control or sandbox guarantees.

## Result retrieval

```text
READ the returned result or completion notification
IF background output-file path provided:
    USE Read on that path
REQUIRE the full noema-result/1 packet
BEFORE judging acceptance:
    MATCH task, unit, agent, plan revision, and assignment revision
PRESERVE late/partial results without accepting them for replaced assignments
```

## Unsupported behavior

```text
REPORT unavailable Agent route, missing noema-agent, unsupported context choice, unobservable terminal state, or required unknown permission behavior
REPORT stalls and approval blocks with their observed state
DO NOT SWITCH routes silently
DO NOT COPY head instructions
DO NOT WEAKEN restrictions
DO NOT TRANSFER live ownership
RESOLVE only within existing authority
IF authority is insufficient:
    REPORT the gap
```

Documented tools alone do not establish native route acceptance.
