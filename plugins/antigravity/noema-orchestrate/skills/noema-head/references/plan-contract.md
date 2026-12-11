# Plan contract

```text
START with plan-template.json
BEFORE checking:
    REPLACE placeholders
IF project conventions name a plan location:
    USE that location
ELSE:
    USE .tmp/noema-orchestrate/<task-id>/plan.json # SHOULD
```

[plan-template.json](plan-template.json) supplies the placeholders.
The plan is one JSON object.

## Fields

Every listed field is required unless marked optional.
An em dash means no separate source constraint.

| Field | Type | Empty allowed | Unique | Value |
| --- | --- | --- | --- | --- |
| `schema` | string | — | — | `noema-plan/1` |
| `task_id`, `objective`, `base_commit` | string | no | — | — |
| `revision` | integer | — | — | ≥ 1 |
| `limits` | object | yes | — | — |
| Optional `limits.max_active` | integer | — | — | Positive. |
| `checkpoints` | record array | yes | — | Checkpoint fields below. |
| `units` | array | no | — | Unit fields below. |
| Unit `id` | string | no | yes | — |
| Unit `role`, `objective`, `agent_id` | string | no | — | — |
| Unit `lifecycle` | — | — | — | `persistent`, `one-shot`, `fresh-required`. |
| Optional unit `profile` | object | no | — | Copy of one six-field profile record. |
| Unit `depends_on` | array | yes | — | Unit IDs. |
| Unit `inputs` | array | yes | — | Pinned inputs only. |
| Input `contract` | — | no | — | — |
| Unit `outputs` | record array | yes | — | Output fields below. |
| Output `name`, `contract` | — | no | — | — |
| Unit `read_paths`, `write_paths`, `protected_paths` | array | yes | — | Repository-relative literal paths. |
| Unit `resources` | array | yes | — | Exclusive resource names. |
| Unit `acceptance` | record array | no | — | Acceptance fields below. |
| Acceptance `id` | — | — | Within unit. | — |
| Acceptance `criterion` | — | no | — | — |
| Unit `verification` | record array | yes | — | Verification fields below. |
| Verification `id` | — | — | yes | — |
| Verification `acceptance_ids` | — | — | — | Unit acceptance IDs. |
| Verification `method`, `expected_evidence` | — | no | — | — |
| Unit `assignment` | string | — | — | empty string until issued. |
| `merge_order` | array | — | — | Unit IDs. |
| Checkpoint `id` | string | no | yes | — |
| Checkpoint `after_units`, `before_units` | array | — | — | Unit IDs. |
| Checkpoint `report` | string | — | — | — |
| Checkpoint `approval_required` | boolean | — | — | — |

Each declared path includes its descendants.
A roster change does not change a unit's profile copy.
A changed profile copy is a plan declaration change.
The head's [Revisions](../SKILL.md#revisions) procedure owns revision advancement.

| Checkpoint condition | State |
| --- | --- |
| Any `after_units` result is unaccepted, or the report is undelivered. | unsatisfied |
| `approval_required` is true and owner approval is unrecorded. | unsatisfied |
| Otherwise | satisfied |

| Input kind | `source` | `revision` |
| --- | --- | --- |
| `path` | Repository-relative path. | Commit. |
| `unit` | Producer unit ID. | empty string |

[Assignments](../SKILL.md#assignments) owns binding `unit` inputs to accepted results.
Pinned inputs are inputs whose exact version a unit's outcome depends on.
Paths that an agent may merely read are not pinned inputs.
An exclusive resource is a shared execution resource that two units cannot safely use simultaneously.
An agent ID identifies one actual conversational instance, not a model, role, or configuration.

## Checker

[Plan and checker](../SKILL.md#plan-and-checker) owns invocation: `check_plan.py <plan> [--active <unit-id> ...]`.
Each violation has one stdout line: `<Class>: <message>`.
Messages name affected units, IDs, and paths.
Diagnostics escape non-ASCII text for strict output encodings.
The checker treats `/` and `\` as path separators in validation and ancestry comparisons.
The checker compares paths without regard to letter case.

| Outcome | Exit |
| --- | --- |
| No violation | 0 |
| One or more violations | 1 |
| Usage error | 2 |

| Class | Violation |
| --- | --- |
| Form | Missing, unreadable, or non-JSON plan; field breaks a structure, type, value, or reference rule, including present `profile` fields. |
| Identity | Repeated unit or checkpoint IDs. |
| Dependencies | Unknown dependency; dependency-only cycle. |
| Acceptance | Missing acceptance criterion; unknown verification acceptance ID. |
| Merge order | Missing writing unit; repeated or unknown unit; order contradicts dependencies. |
| Paths | Absolute path; `..`; glob. |
| Writes | Overlapping writes between dependency-unordered units. |
| Pinned inputs | `path` overlaps a dependency-unordered unit's writes; `unit` producer is not a direct or transitive dependency. |
| Resources | Same exclusive resource in dependency-unordered units. |
| Lifecycle | One agent ID has different lifecycles or `profile` values, including present versus absent; reused `one-shot` or `fresh-required` ID; dependency-unordered units share a `persistent` ID. |
| Checkpoints | Unknown unit; cycle containing a checkpoint edge in combined dependency/checkpoint order, within one checkpoint or across several. |
| Limits | Present `max_active` is not a positive integer. |
| Active set | With `--active`: unknown unit; exceeds `max_active`; a unit and one of its dependencies; shared agent ID; Writes, Pinned inputs, or Resources conflict. |

A checkpoint edge orders each `after_units` unit before each `before_units` unit of that checkpoint.
The checker validates supplied declarations only.
The checker does not read the roster.
The checker does not:

- enforce runtime permissions;
- detect undeclared writes;
- verify result acceptance;
- establish independence.

Revision history and assignment issuance are outside its input.
The checker does not modify files.
The only concurrency limit is the plan's `limits.max_active`.
Omission declares no limit.
