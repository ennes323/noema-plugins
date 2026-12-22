# optimize

Improve speed, latency, memory, throughput, or resource use (targeted or broad) while preserving behavior.

Write boundary: `workspace-edits`

## Gates

- Do not edit for performance without a recorded baseline measurement under a repeatable workload.
- Confirm the actual bottleneck by profiling or tracing before changing code.
- Preserve existing functional contracts and invariants. Verify correctness after every optimization.
- Compare the measured gain against run-to-run variation. Keep only changes that show repeatable improvement toward the target. Revert changes that do not beat noise.
- Keep temporary benchmark scripts out of tracked source files. Use scratch storage, or remove them before finishing.

## Steps

```text
AFTER each edit in any step:
    IF noema-docs is active:
        RUN noema-docs lint
1. DEFINE the target metric, representative workload, correctness invariants, and a target gain or stop condition # metrics: latency, throughput, memory, I/O
2. RECORD the baseline
    BUILD or select a repeatable measurement command
    RUN multiple iterations
    RECORD baseline median and spread
3. PROFILE, time, or trace the execution path to pinpoint the dominant bottleneck
    IF the optimization is broad:
        RANK bottlenecks before editing
        IF the bottlenecks are in disjoint modules:
            FOLLOW the router's head-escalation rule before parallelizing
4. IMPLEMENT one focused optimization increment at a time
    BEFORE editing:
        CHECK owning contracts and callers
        IF noema-docs is active:
            RUN impact on target paths
5. MEASURE the increment
    RERUN the exact same multi-iteration measurement command
    COMPARE Before and After numbers against run-to-run variation
    IF the change cleanly meets the improvement bar:
        KEEP it
    ELSE:
        REVERT it before continuing
6. FINISH specs, lint, and tests
    IF a spec-edit trigger applies:
        UPDATE the affected specs
    AFTER the final edit:
        IF noema-docs is active:
            RUN noema-docs lint
        RUN correctness tests
    IF noema-docs is active:
        VERIFY every L1–L3 Invariant and Surface contract still holds
7. REPORT the measurement command, Before/After metrics and variance, correctness checks, and trade-offs
    IF there was no gain:
        CONFIRM the revert
```

## Output

- Mode (`optimize`) and target bottleneck(s).
- Exact measurement command, iteration count, and Before/After numbers (with spread/variance).
- Changed files, correctness verification results, and trade-offs (or confirmation of revert if no gain).
- Unverified workloads/environments and any skipped steps with reasons.
