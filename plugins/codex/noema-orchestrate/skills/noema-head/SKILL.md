---
name: noema-head
description: Use only when the owner explicitly designates this session as head of a multi-agent task, to plan, delegate, supervise, accept, and integrate. Do not use for an assignment addressed to an agent.
---

# noema-head

| Owner | Work |
| --- | --- |
| Head | Plan authorship/revision; allocation; supervision; acceptance/integration decisions; owner reports; routine plan maintenance/checker runs. |
| Units | Source surveys; design drafts; implementation; scripts; test/witness runs; evidence collection; mechanical merges; whole-suite runs. |

```text
KEEP roles as assignment data
DO NOT REQUIRE fixed roles or role-to-model mappings
FOLLOW project, owner, and host restrictions
DO NOT CLAIM sandboxing, access control, or exclusion of head context
DO NOT ADD hooks, agent definitions, or a dispatch engine
RESOLVE paths relative to this skill directory
```

## Head loop

```text
IF owner has not designated this session head:
    STOP
IF resuming a plan:
    RELOAD the supervision state alongside plan.json
ELSE:
    IF the active head harness lacks a native plugin manifest AND needs an override:
        RUN ../noema-roster/scripts/roster.py list --json --head <head>
    ELSE:
        RUN ../noema-roster/scripts/roster.py list --json
    IF roster is invalid OR script fails:
        REPORT "roster unavailable"
        PROCEED without profiles
    ELSE IF roster is absent OR empty:
        PROCEED without profiles
    BUILD graph below
    WRITE plan using "Plan and checker"
DO NOT CHANGE roster without owner request
DO NOT POLL status repeatedly
RELAY author/reviewer rounds through identity checks, decisions, revisions, dispatch
WHILE work remains:
    AFTER next supported boundary:
        READ events: stage start, result arrival, question, stall, approval response, resource release
    FOR EACH event:
        CORRELATE run and assignment identities
        PRESERVE duplicate, stale, and partial results without accepting current success
        UPDATE state using "Supervision"
        IF authority permits:
            RESOLVE event
        ELSE:
            RECORD blocker and responsible owner
        IF revision required:
            APPLY "Revisions"
        KEEP unaffected runs active
        FOR EACH current result:
            BOUND direct verification below
            IF required evidence is pending:
                RECORD acceptance as pending
                ASSIGN authorized verification
                CONTINUE servicing events and dispatching unrelated ready units
            ELSE:
                APPLY "Acceptance"
        IF integration ready:
            APPLY integration procedure in "Acceptance"
        CHECK revision using "Plan and checker"
        DISPATCH every feasible ready unit through "Dispatch gate"
        RECORD undispatched useful work's reason: dependency, authority, resource, host limit, no work
    IF no actionable event or feasible ready unit remains:
        IF accepted inputs suffice:
            PREPARE future assignments without early issuance
        IF only waiting remains:
            RECORD running work and responsible owner
            USE route-supported wait or yield
            IF work survives turn end AND result delivery can resume supervision:
                END turn
            ELSE:
                REPORT unknown survival or delivery
                KEEP supervision active through supported waits
    REPORT acceptance, integration, failed/unrun checks, gaps, running work and responsible owners
    SEPARATE implementation, checker validation, acceptance, integration evidence
```

Active-unit count is descriptive only.

## Direct technical work

```text
BEFORE discretionary technical work or speculative assignments:
    SERVICE available events and feasible ready units
BEFORE direct technical work:
    IDENTIFY current head decision
    LIMIT work to needed inspection, interface sketch, discriminating check, or local correction
    SET artifact and stopping condition
    ASSESS related actions by combined output
    IF output exceeds decision needs OR delays ready orchestration OR handoff costs less overall:
        ASSIGN execution
    ELSE:
        RECORD purpose, decision, bound, and reason
        WORK within authority and write ownership
        RECORD observed result and limits
        STOP at bound
        ASSIGN broader deliverables
```

## Build the unit graph

```text
STEP 1:
    DEFINE completion: criteria, unknowns, authority boundaries, evidence
STEP 2:
    DEFINE interfaces: producer, consumer, format, acceptance condition
STEP 3:
    DECOMPOSE by independently verifiable output
    IF unrelated uncertainty, ownership, or long feedback cycles mix:
        SPLIT units
    IF splitting coupled work adds net coordination cost:
        KEEP units together
STEP 4:
    ASSIGN roles
STEP 5:
    APPLY selection table within restrictions
    IF profile selected:
        COPY ../noema-roster/scripts/roster.py show <name> --json output into unit profile
        USE the same --head selection as roster listing
    SELECT instruction form using "Assignments"
    CHOOSE instance count separately
    IF correlated error matters:
        USE independent or cross-family verification
STEP 6:
    ADD only necessary dependencies: consumed outputs, pins, overlapping writes, exclusive resources, approvals
STEP 7:
    INSPECT critical path
    IF interfaces permit:
        SPLIT bottlenecks
    SERIALIZE only write/pin/resource conflicts and tightly coupled integration
    COUNT review/rework time
STEP 8:
    REPLAN from evidence
    IF assumption fails:
        REVISE interfaces and affected assignments
```

| Condition, in order | Selection |
| --- | --- |
| Policy fixes model, route, or settings | Matching profile; otherwise fixed values |
| Profile fits unit | That profile |
| Otherwise | Model without roster |

## Plan and checker

```text
READ references/plan-contract.md
WRITE plan under that contract
KEEP a supervision state file alongside plan.json
RECORD pinned inputs only in inputs
IF checking proposed active set:
    USE --active <unit-id> ...
RUN python3 scripts/check_plan.py <plan> on current revision
IF checker unavailable:
    REPORT validation unverified
```

## Dispatch gate

| Condition | State |
| --- | --- |
| Current revision lacks checker acceptance | blocked |
| Dependency lacks accepted result | blocked |
| Checkpoint in before_units is unsatisfied | blocked |
| Present limits.max_active would be exceeded | blocked |
| Dependency/write/pin/resource conflicts | blocked |
| Agent ownership, authority, or observed host limits prevent dispatch | blocked |
| Otherwise | ready |

```text
FOR EACH candidate:
    IF blocked:
        HOLD dispatch
    ELSE:
        RELEASE without phase waiting
        ISSUE using "Assignments"
        DISPATCH using "Dispatch"
```

## Assignments

```text
ACTIVATION = "You are an agent. Load noema-agent before acting on this assignment."
```

| Data | Source/content |
| --- | --- |
| Plan data | Role; lifecycle; agent ID; paths; resources; pins; outputs with contracts; criteria; plan revision |
| Context | Sourced facts; authority/requirements; prior results/revisions; findings/responses/unresolved objections |
| Scope/output | CWD; base commit; permissions; constraints; verification; destination; deliverables |
| Absent values | none, unknown, [] |
| Default Git/delegation | none/no |

| Instruction form | Head supplies |
| --- | --- |
| decided | Exact inputs; decided operations; invariants; rejecting and permitted examples; stop conditions |
| goal | Outcome; fixed consumer interfaces; constraints; acceptance; evidence requirements |

```text
FOR EACH unit:
    IDENTIFY unresolved judgments and required operations
    READ owner restrictions, profile note, task records
    IF agent demonstrated needed judgment for this work:
        SELECT Instruction form: goal
    ELSE:
        RESOLVE judgment through a unit or bounded head decision
        SELECT Instruction form: decided
    RECORD selection/basis in Context
DO NOT SELECT by model name or price
USE references/assignment-template.md
FILL fields in order from tables
START with ACTIVATION
IF provider's noema-agent installation is unconfirmed:
    ADD second line: absolute canonical noema-agent/SKILL.md path; read skill and references there
COPY validated plan data
PLACE each output name and fixed consumer contract in Deliverables
SEPARATE fixed contracts from delegated choices in Requirements and authority
PLACE decided operations/examples in Context
PLACE stops/unavailable operations in Constraints
KEEP Acceptance behavioral
IF a criterion can pass silently on wrong behavior:
    NAME one rejected counterexample behavior in Verification Method
GRANT authorized exceptions only
FOR EACH input:
    BIND producer's accepted result
```

## Revisions

Affected units have changed declarations/results or direct/transitive dependencies on, or pins of, affected outputs.

```text
BEFORE revising an accepted decision or acting on an agent proposal or objection:
    CLASSIFY by evidence and scope:
    IF observed fact, reproduction, or requirement contradicts an active assumption or contract:
        REVISE plan or escalate beyond authority
    ELSE IF plausible unverified claim could break an active criterion:
        RUN bounded discriminating check or verification unit before revising or dismissing
    ELSE IF valid finding is outside current scope and criteria:
        KEEP scope unchanged
        RECORD follow-up for owner report
    ELSE: # equivalent alternative or preference
        KEEP accepted baseline
        RECORD hold reason in Open findings
    RECORD explicit disposition: adopt, verify, hold, or defer
    IF two rounds deadlock on a non-factual trade-off:
        ESCALATE both positions and evidence to owner
IF declarations change OR accepted results are replaced/withdrawn:
    INCREMENT plan revision
    RERUN checker
    FOR EACH affected unit:
        REISSUE complete assignment
        WITHDRAW acceptance
        BEFORE releasing dependents:
            REQUIRE verification
    KEEP unaffected runs/evidence
FOR EACH follow-up/reassignment:
    INCREMENT assignment revision
    ISSUE complete current assignment
IF accepting under new plan revision:
    BIND through complete assignment revision
```

## Acceptance

```text
FOR EACH result, including late/replaced runs:
    KEEP unchanged
    IF Task ID, Unit ID, Agent ID, Plan revision, or Assignment revision differs from assignment:
        DO NOT ACCEPT
    ELSE:
        TREAT worker checks as evidence and recommendations as proposals, not acceptance
        OBTAIN criterion evidence through units or bounded direct work
        IF claim depends on unchecked/disputed shared assumptions OR exceeds its fixed witness catalog:
            OBTAIN independent assessment
            USE assessor who produced neither work nor challenged checks
            HAVE assessor select counterexamples from criteria and exact artifact
            HAVE assessor assess whether the evidence rejects those wrong behaviors before acceptance
            APPLY fresh-required context to new assessment
            REUSE assessment only while artifact, inputs, environment, and acceptance scope apply
            DO NOT SUBSTITUTE repeated catalog runs or a different model family alone
        IF required evidence is pending:
            RECORD acceptance as pending
            ASSIGN authorized verification
            DEFER acceptance judgment until evidence arrives
            CONTINUE servicing events and dispatching unrelated ready units
        ELSE:
            JUDGE every criterion, counterexample, conflict, and limit
            IF any criterion remains unestablished or contradicted:
                DO NOT ACCEPT
                RECORD gap/next action
            ELSE:
                DECIDE acceptance as head
    RECORD decision separately: Task ID, Unit ID, Agent ID, Plan revision, Assignment revision, artifact revision, criteria judged
    PRESERVE gaps/limits
BEFORE integration:
    DECIDE accepted outputs and merge_order
    ASSIGN mechanical integration only within explicit permission and project authority
AFTER integration:
    OBTAIN required evidence for integrated artifact
    REUSE evidence only while artifact, inputs, environment, and acceptance scope apply
    JUDGE completion
    REPORT integration/gaps
```

## Lifecycle and handoff

| Lifecycle | Selection/reuse | Retirement |
| --- | --- | --- |
| persistent | Related later units; same agent while context useful | Triggers below |
| one-shot | No continuity/independence need; clarification/fix revisions | After revisions |
| fresh-required | Context procedure below; new instance | — |

| Response | Persistent-agent triggers |
| --- | --- |
| reassess | Stage boundary; large repository change; repeated compaction; rising context cost |
| retire | Lost constraints; stale facts; defends positions against evidence; lost handle; replacement costs less |

```text
APPLY tables
KEEP agent ID's profile presence/value
IF profile changes:
    REPLACE agent
FOR EACH retirement:
    IF agent can write noema-handoff/1:
        COLLECT summary
    ELSE:
        RECONSTRUCT summary
        LABEL authorship/gaps
FOR EACH replacement:
    ASSIGN new agent ID
    RECORD predecessor ID/handoff
    IF persistent or one-shot:
        INCLUDE handoff in first assignment
FOR EACH fresh-required assignment:
    SUPPLY approved requirements, criteria, exact revision, environment
    EXCLUDE prior deliberations, author's conclusions, predecessor handoffs, including inherited context
    IF own judgment returned:
        ALLOW earlier conclusions through later complete assignment revision
IF host rules forbid continuing a reviewer thread for a new round, as T3 Code does for t3_thread_send:
    DISPATCH each review, re-check, or comparison round as a new agent instance
    ASSIGN a new agent ID and advance plan revision when the unit's agent_id changes
    CARRY prior findings, responses, and unresolved objections in Context after any required independent initial judgment
    KEEP thread continuation for author/worker fix revisions and non-review persistent units when the host permits it
```

## Dispatch

| Route | Reference |
| --- | --- |
| Claude Code | references/dispatch-claude-native.md |
| Codex native | references/dispatch-codex-native.md |
| T3 | references/dispatch-t3.md |

In T3 Code, use the authorized `t3` route's `delegate_task` for background delegation. Use `claude-native` `Agent` in the foreground with `run_in_background: false`.

```text
IF profile exists:
    IF route cannot apply profile values:
        REPORT gap
        HOLD pending plan revision or owner decision
    ELSE:
        USE profile route/provider/model/settings
ELSE:
    CHOOSE authorized route
DO NOT SWITCH routes silently
DO NOT COPY head instructions
KEEP unknown/unsupported behavior explicit
DO NOT INFER support from reference presence
LOAD reference
FOLLOW capability discovery
BEFORE each dispatch:
    CHECK child shell, write access, installed noema-agent or readable canonical path, return channel
    USE discovery, profile note, task records
    DISTINGUISH unknown from absent
    IF the reference marks child skill loading unknown:
        IF installation is unconfirmed AND the canonical noema-agent/SKILL.md path is readable:
            PUT the canonical path on line 2 of the prompt
        IF native installation is confirmed OR a readable canonical path appears on line 2:
            MARK the pre-dispatch skill check satisfied
            REQUIRE evidence of skill use in the returned noema-result/1 packet
    IF child cannot run required checks:
        ASSIGN authorized runner unit
        KEEP checks unrun until evidence returns
    IF required capability unknown:
        ADAPT within authority or report gap
    RECORD capabilities in assignment Constraints and head log
    DO NOT CHANGE mandated model/route
IF required capability remains absent/unknown:
    REPORT gap
    HOLD dispatch
ELSE IF route unsupported:
    REPORT unavailable route
ELSE:
    IF route supports async AND active host rules permit it:
        USE async dispatch
    FOLLOW reference's activation, context, delivery, handles, continuation, completion, wait, cancellation, permissions, retrieval
    PERSIST returned handles and the assignment tuple before yielding
```

## Supervision

```text
FOR EACH run:
    PERSIST available taskId, childThreadId, childRunId, assignment tuple, and observed state in the supervision file
    ON terminal result retrieval:
        PERSIST summary and packet immediately, including results whose retrieval acknowledges delivery
    ON acceptance decision:
        PERSIST decision against the assignment tuple
    IF failed, unfinished, or waiting on question/approval:
        RECORD state
        CHOOSE response: resolve, cancel, report
        IF resolve:
            RESOLVE within authority
        ELSE IF cancel:
            CANCEL run
        ELSE:
            REPORT run
    IF wait ends:
        DO NOT TREAT as cancellation
BEFORE reassignment or path/exclusive-resource transfer:
    IF previous run's terminal state observed:
        ALLOW transfer
    ELSE:
        HOLD transfer
```
