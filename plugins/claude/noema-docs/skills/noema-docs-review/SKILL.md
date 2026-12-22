---
name: noema-docs-review
description: Use when the user requests a read-only code review of a diff range, or of changes against a base within a stated scope. Checks defects, L1-L3 invariants, blast radius, spec drift or bloat, and test discipline. Do not use to implement, fix, refactor, or edit files.
---

# noema-docs-review

Keep the review read-only. Do not edit files, commit, check out branches, or write temporary report files.

## Procedure

```text
RESOLVE the reviewed state and scope from A..B or a base and paths
IF the reviewed state or scope is ambiguous:
    ASK for the missing input
IF .noema-docs.json exists at the repository root:
    DETERMINE whether the reviewed state matches the working tree
    IF reviewing A..B:
        VERIFY that B equals clean HEAD, including untracked files
    IF the reviewed state matches:
        RUN python3 <skill>/../noema-docs/scripts/noema_docs.py impact --changed <range-or-base>
        RUN python3 <skill>/../noema-docs/scripts/noema_docs.py lint --changed <range-or-base>
    ELSE:
        RECORD spec checks under Unverified with the state needed to run them
ELSE:
    MARK axes 1–3 "not run (no .noema-docs.json)" in the checks summary
READ the diff, affected callers, and data flow
CHECK general defects and each applicable review axis
```

`<skill>` is the directory of this file. Respect the supplied scope in the findings. Use output outside that scope only to trace the effect of an in-scope change. If `impact` reports a tracked open Work document for the reviewed scope, use it as reference context for intent and drift without letting it override L1–L3 invariants.

| Axis | What to check | Severity |
| --- | --- | --- |
| 1. Intent / Invariant Violation | The code violates an L1, L2, or L3 Invariant or Non-goal without explicit authorization. | Major. Use critical for a security breach or data loss. |
| 2. Unchecked Blast Radius | The change breaks a reverse `Uses:` dependent or a domain invariant identified through impact. | Major. |
| 3. Contract Drift or Spec Bloat | Truly unrouted new code (R7), a missing Surface, Invariant, or Uses change, or spec text that adds option-by-option prose, exit-code tables, internal helper names, or branch-by-branch detail. | Minor. Use major if the spec now misleads consumers. |
| 4. Reckless Testing & Dead Guards | A new or changed test mirrors implementation, pins hashes or bytes, checks only keyword substrings, or has no assertion that fails for a broken promise or bug. Check for guards added solely for impossible test inputs. | Minor when there is no current wrong output. |

For axis 3, compare each feature under `code changed, spec unchanged` in the lint output with its code change. An entry is a candidate, not a finding.

Always run axis 4, including in repositories without a spec. Inspect assertions and name a plausible broken behavior. If execution against the base is needed to determine whether the test catches that behavior, record the check under Unverified.

## Report

Lead with findings ordered critical, major, then minor. Give each finding Location, Severity, Condition, Impact, and Evidence. Use these severities.

- `critical` applies to a security breach or data loss.
- `major` applies to incorrect behavior on a normal path, or an unauthorized invariant or dependent-contract break.
- `minor` applies to an edge case, maintainability risk, contract drift, spec bloat, or reckless test with no current wrong output.

Say **No defects found** when the evidence supports it. Distinguish observed facts from inference. Use an **Unverified** section for unknowns and the evidence needed to resolve each one. End with the review scope and checks performed.
