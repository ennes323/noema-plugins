# test

Strengthen regression defense with high-signal invariant, edge-case, failure-path, or characterization tests.

Write boundary: `workspace-edits`

## Gates

- Do not write filler tests that merely mirror implementation steps, pin arbitrary wording/hashes, or chase line coverage.
- For every permanent test, name the invariant, surface contract, or failure mode it protects. Also name a concrete code defect that makes it fail.
- Do not add production guards solely to reach impossible test inputs. Do not weaken existing assertions.
- If auditing tests uncovers a real production defect, report it or switch to `bugfix` with owner scope. Do not encode broken behavior in tests.
- Match neighboring test size, fixtures, and test seams.

## Steps

```text
AFTER each edit in any step:
    IF noema-docs is active:
        RUN noema-docs lint
1. IDENTIFY the target code, invariants, boundary conditions, and failure paths
    IF noema-docs is active:
        READ the owner's L3 Invariants, Tests:, and Test seam:
        USE Invariants and Test seam: as the primary audit checklist
2. AUDIT existing tests for unprotected promises and missing pre-refactor characterization coverage
3. DRAFT the test inventory
    FOR EACH planned test:
        STATE the protected promise and a plausible broken behavior that would fail it
        IF you cannot name both:
            DROP the test
4. IMPLEMENT the tests concisely
    USE the owning Tests: paths and existing test seam
5. WITNESS each new test
    IF planting a defect is practical and inside permitted write paths:
        SEE the test fail against a planted defect
        REVERT the planted defect
        SEE the test pass on current code
    ELSE:
        REPORT the test as unwitnessed
        DO NOT claim that inspection proved failure
6. FINISH routes, lint, and tests
    IF a new test file falls outside existing routes:
        UPDATE L3 Tests: routes
    AFTER the final edit:
        IF noema-docs is active:
            RUN noema-docs lint
        RUN the new tests and neighboring suite
7. REPORT every added test with the promise it protects, witness status, and verification output
```

## Output

- Mode (`test`) and audited scope.
- List of each new or strengthened test with the promise it protects, defect it catches, and witness status (`witnessed` or `unwitnessed`).
- Executed test commands and pass/fail results.
- Unverified paths (if any) and skipped steps with reasons.
