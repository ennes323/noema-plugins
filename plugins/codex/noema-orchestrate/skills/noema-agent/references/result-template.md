# Result
Schema: noema-result/1
Task ID: <task-id>
Unit ID: <unit-id>
Plan revision: <plan-revision>
Assignment revision: <assignment-revision>
Agent ID: <agent-id>
Status: <complete|partial|blocked>

## Acceptance results

- ID: <acceptance-id>
  State: <complete|partial|blocked>
  Answer: <outcome and key judgment>
  Evidence IDs: []
  Gap: none

## Assumptions

- Assumption: <narrow routine choice>
  Basis: <supporting source or reason>
  Effect: <effect on the outcome>

## Evidence

- ID: <evidence-id>
  Source: <file and line or execution record>
  Observation: <observed fact and its limits>

## Checks

- ID: <check-id>
  Command or method: <command or inspection>
  State: <pass|fail|not_run|running>
  Exit code: unknown
  Evidence IDs: []

## Changes
State: <observed|unknown>
Paths: []
Summary: <changes or none>

## Running

- Handle: <process or task handle>
  Log: <log location or unknown>
  Owner: <responsible owner>
  Affected acceptance IDs: []

## Handoff
Deliverables: []
Remaining work: none
Decisions needed: none
Handoff summary: <noema-handoff/1 summary when retiring; otherwise none>
