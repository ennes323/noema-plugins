# implement

Deliver a concrete feature or behavior change with the smallest complete solution and appropriate verification.

Write boundary: `workspace-edits`

## Gates

- Read owning code and applicable contracts before editing.
- Prefer the smallest complete solution that matches existing conventions. Preserve unrelated changes.
- Do not weaken tests, assertions, or lint checks solely to obtain a pass.
- Separate implementation claims from actually executed verification results.

## Steps

```text
AFTER each edit in any step:
    IF noema-docs is active:
        RUN noema-docs lint
1. CONFIRM target scope, acceptance criteria, and files to touch
2. INSPECT owning code, callers, and contracts
    IF noema-docs is active:
        RUN impact on target paths before editing
3. PLAN the minimal change set and test updates
    IF disjoint parallel write sets exist:
        FOLLOW the router's head-escalation rule
4. IMPLEMENT the change in local conventions
    DO NOT bundle unrelated refactors
5. ADD or update focused tests for the new or modified promise
    USE the existing test seam
6. INSPECT the diff for unintended changes
    IF a spec-edit trigger applies:
        UPDATE the affected specs
7. RUN all relevant checks, lint, and tests after the final edit
    IF noema-docs is active:
        RUN noema-docs lint
    REPORT verified outcomes
```

## Output

- Mode (`implement`) and concise outcome summary.
- Changed files and contract/spec updates (if any).
- Tests and checks run with exact pass/fail results.
- Unverified items and any skipped checklist steps with reasons.
