# explain

Trace how existing code, architecture, or execution flow works.

Write boundary: `read-only`

## Gates

- Do not edit project code or documents, create commits, or run mutating commands. Follow the router's read-only rule for other files.
- Back every structural or behavioral claim with inspected files, symbols, or call sites.
- State gaps and unverified paths explicitly. Do not fill missing code reads with guesses.

## Steps

```text
1. CONFIRM the question, entry point, and scope boundary to trace
2. READ architectural specs or entry documents first
    IF noema-docs is active:
        READ the relevant L1–L3 contracts before tracing code
3. TRACE the real control flow and data flow: entry points, callers, callees, state boundaries
4. IDENTIFY along the path: active invariants, implicit assumptions, failure modes, side effects
5. VERIFY that every cited file path, symbol name, and line range matches the current files on disk
6. PRESENT a concise walkthrough ordered from entry to outcome
    SEPARATE observed facts from inference
```

## Output

- Mode (`explain`) and traced scope.
- Ordered architecture or execution flow with file and symbol references.
- Key invariants, side effects, and edge/failure paths.
- Unverified areas (if any) and skipped checklist steps with reasons.
