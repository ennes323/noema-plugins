# bugfix

Reproduce a defect, isolate its root cause, apply the smallest clean fix, and lock in a regression test.

Write boundary: `workspace-edits`

## Gates

- Reproduce the failure before editing production code:

  ```text
  IF missing access or environment blocks reproduction:
      STOP
      REPORT the blocker
  IF the failure is intermittent:
      NARROW the trigger
      CAPTURE diagnostic evidence
      STATE the confidence limits
  ```

- Fix the root cause. Do not mask symptoms. Revert exploratory edits from disproved hypotheses.
- Do not silently weaken an invariant or existing test assertion to make broken behavior pass. Before you change a contract, distinguish a code defect from a wrong or outdated spec.
- Witness the regression test:

  ```text
  IF a deterministic trigger or seam exists:
      SEE the test fail before the fix, or with the fix temporarily reverted
      SEE the test pass after the fix
  ELSE:
      REPORT the test as unwitnessed
      STATE the same confidence limits as in the reproduction gate
  VERIFY that neighboring behavior did not regress
  ```

## Steps

```text
AFTER each edit in any step:
    IF noema-docs is active:
        RUN noema-docs lint
1. RECORD expected behavior, observed failure, and exact trigger conditions
2. REPRODUCE the defect with a minimal command or failing test
    IF the failure is intermittent:
        CAPTURE narrowed diagnostic evidence
3. TRACE the failure to its root cause
    VERIFY intended behavior against git history and contracts
    IF noema-docs is active:
        RUN impact on candidate paths
        IF existing code contradicts a documented Invariant:
            FOLLOW noema-docs before deciding which one is wrong
4. WRITE or tighten a permanent regression test
    WITNESS its failure, or RECORD unwitnessed, under the witness gate
5. IMPLEMENT the smallest root-cause fix
    REMOVE temporary instrumentation and dead exploratory edits
6. FINISH specs, lint, and tests
    IF a spec-edit trigger applies:
        UPDATE the affected specs
    AFTER the final edit:
        IF noema-docs is active:
            RUN noema-docs lint
        RUN the regression test and neighboring suites
7. REPORT the root cause, minimal fix, regression test, and before/after verification evidence
```

## Output

- Mode (`bugfix`) and root cause summary.
- Reproduction method (before fix vs after fix, or intermittent evidence and limits).
- Changed files and the permanent regression test added.
- Checks run, any remaining unverified paths, and skipped steps with reasons.
