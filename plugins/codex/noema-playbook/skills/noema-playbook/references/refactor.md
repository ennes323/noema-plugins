# refactor

Execute structural refactoring or rule-based API/version migration while preserving behavior across verifiable increments.

Write boundary: `workspace-edits`

## Gates

- Lock a behavior-preservation baseline before structural edits: existing tests, characterization tests, and invariants.
- Keep behavior changes out of scope unless explicitly requested. Do not bundle unrequested features into a refactor.
- For a migration or upgrade, prove completeness:

  ```text
  BEFORE broad edits:
      WRITE explicit Before -> After transformation rules
  AFTER the edits:
      SEARCH the target scope for remaining Before patterns
      REPORT zero matches or an explicit list of intentional exceptions
  ```

- Apply changes in verifiable increments. Keep builds and tests green between steps.

## Steps

```text
AFTER each edit in any step:
    IF noema-docs is active:
        RUN noema-docs lint
1. STATE the structural or migration goal, invariants that must hold, and explicit out-of-scope behavior changes
2. MAP full blast radius, callers, and reverse dependents
    IF noema-docs is active:
        RUN impact <paths...> --depth all on the affected paths
3. VERIFY that existing baseline tests pass
    IF a boundary that must not change is under-tested:
        ADD focused characterization tests first
4. PLAN ordered increments, or a Before -> After migration rule table
    IF disjoint write sets exist:
        FOLLOW the router's head-escalation rule
5. EXECUTE each increment cleanly
    KEEP builds and targeted tests green between steps
6. CHECK migration completeness under the migration gate
7. FINISH specs, lint, and tests
    IF routes or contracts moved:
        UPDATE L3 specs and catalogs in the same change
    AFTER the final edit:
        IF noema-docs is active:
            RUN noema-docs lint
        RUN full affected test suites
    REPORT results
```

## Output

- Mode (`refactor`) and structural or migration summary.
- Baseline established, increments (or transformation rules) executed, and migration residual-search result (if applicable).
- Changed files, spec/route updates, and full verification output.
- Unverified areas and any skipped steps with reasons.
