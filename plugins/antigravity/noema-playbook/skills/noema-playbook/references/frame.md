# frame

Turn an ambiguous or broad request into crisp goals, non-goals, constraints, and verifiable done criteria.

Write boundary: `read-only`

## Gates

- Do not edit project code or documents. Do not start implementation. Follow the router's read-only rule for other files.
- Separate Goals, Non-goals, Constraints/Invariants, and verifiable Done criteria explicitly.
- Resolve routine conventions from the repository. Ask the owner only for decisions that materially change scope or outcome.

## Steps

```text
1. CAPTURE the raw request, stated motivation, and any hard constraints
2. SHOW the understood goal and its priorities in one or two sentences
    DO NOT inspect code broadly or dispatch agents before this step ends
    IF the request allows different goals or priorities that lead to different work:
        IF this session is an assigned agent:
            RETURN the question in the result packet
            STOP
        ASK the owner one question
        STOP until answered
    # A clear request needs no answer.
3. INSPECT relevant project rules, boundaries, and neighboring code
    IF noema-docs is active:
        LOOK UP the relevant L1–L3 contracts
4. DRAFT concise Goals, Non-goals, Invariants/Constraints, and observable Done criteria
    IF noema-docs is active:
        ALIGN them so that they map into later L3 spec updates
5. PARTITION open questions: routine defaults, material owner decisions
    FOR EACH routine default:
        RESOLVE it from the codebase
        STATE the assumption
6. ASSESS task size and risk
    NOTE the next phase: design, implement, or a split into phased or parallel units
    IF the scope splits into independent parallel units AND noema-orchestrate is available:
        NOTE noema-head as an option for the owner to designate
7. PRESENT the framed brief
    IF this session is an assigned agent:
        RETURN open questions in the result packet
    ELSE:
        ASK only the material owner questions that block the next phase
```

## Output

- Mode (`frame`).
- Framed brief: Goals, Non-goals, Constraints/Invariants, and Done criteria.
- Resolved routine defaults vs material open questions (if any).
- Recommended next mode (`design`, `implement`, `refactor`, or phased split).
