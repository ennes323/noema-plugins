# design

Produce a grounded technical design and trade-off comparison.

Write boundary: `read-only`

## Gates

- Do not edit project code or documents. Do not write speculative implementation code. Follow the router's read-only rule for other files.
- Compare at least two concrete options when a real architectural trade-off exists. Include the smallest viable change.
- State affected invariants, public surface changes, blast radius, and test seam explicitly.
- If reading code alone cannot decide a critical fork, recommend a bounded PoC. Do not guess.

## Steps

```text
1. CONFIRM goals, non-goals, and constraints
    IF they are still ambiguous:
        STOP this mode
        ROUTE to frame first
2. INSPECT owning modules, callers, and reverse dependents
    IF noema-docs is active:
        RUN impact on candidate paths
        INCLUDE impact owners and reverse Uses: dependents in the blast radius
        NOTE whether the design triggers any L1–L3 spec edits
3. DEFINE core data shapes, interface boundaries, invariants that must hold, and invariants that intentionally change
4. COMPARE concrete design options by complexity, risk, reversibility, and performance
    CHOOSE one recommendation
5. DEFINE the verification strategy, test seam, and any rollout, compatibility, or rollback constraints
6. PRESENT the design record before implementation begins
    FLAG unverified assumptions and bounded PoC questions
    IF the design is large AND its module boundaries are disjoint:
        OUTLINE candidate write sets for a noema-head session that the owner may designate later
```

## Output

- Mode (`design`) and problem statement.
- Affected boundaries, invariants, and blast radius.
- Option comparison table and recommended design (interfaces, data flow, key decisions).
- Verification plan / test seam and any open risks or PoC needs.
