---
name: noema-docs
description: Use before you change code or specs in a project with .noema-docs.json, or when you set up that file. Find feature contracts, code owners, dependents, and test seams offline. Check the form of L1-L3 specs.
---

# noema-docs

The spec defines the behavior that the code must keep. Each modern document uses `Form: noema-docs/3`. Each parent has a catalog of its children.

The agent maintains the spec. Decide spec content yourself. Report each spec change after you make it.

| Layer | Path | Content |
| --- | --- | --- |
| L1 | Config `l1` | Project scope, common invariants, domains, and terms |
| L2 | `<domains>/<domain>/index.md` | Domain boundary, code route, common invariants, and features |
| L3 | `<domains>/<domain>/<feature>.md` | One feature, its public surface, invariants, relations, and verification |

| Term | Meaning |
| --- | --- |
| Feature | A capability with one L3 document and a named consumer. |
| Surface | The public names through which consumers use a feature, with one outcome per name. |
| Invariant | A promise that holds when its stated conditions apply. `Why:` states the harm if it breaks. |
| Relation | A dependency declared in `Uses:` on another feature. |
| Code route | A path or glob in `Code:` that maps a change to a feature or domain. |
| Test seam | The test entry point and the result the test can observe. `Tests:` names the test files. |
| Catalog | A generated table of child titles, links, and summaries. |
| Legacy document | A spec with no `Form:`, or with form 1 or 2. The tool uses its routes and links. |

## Commands

Run `python3 <skill>/scripts/noema_docs.py <command>` from the project root. Read [the format](references/format.md) when you write a spec.

| Command | Use |
| --- | --- |
| `list [target]` | List the project, a domain, a feature, or work (`work:`, `plan:<plan>`, `work:<id>`). |
| `show <target>` | Read the contract with its Non-goals and parent Invariants, or the work card. Use `l1`, a domain, a feature ID, a plan/work ID, or a path. |
| `impact <paths, folders, or IDs...> [--depth N \| --depth all]` | Find owners and walk reverse `Uses:` relations, or preview a plan/work's declared impact. With 3 or more owners, the output omits contract text. |
| `impact [plan:<p> \| work:<id>] --changed BASE [--depth N \| --depth all]` | Find owners from a diff, or compare a plan/work's declared scope against the diff. |
| `lint [DOC... \| --all \| --changed BASE \| --changed-paths FILE] [--strict]` | Check the selected documents and routes. |
| `new <domain>/<name> \| plan:<p> \| work:<item> \| work:<p>/<item> --title T --summary S` | Create a document from its template and update its parent catalog when applicable. |
| `catalog <l1 \| domain \| plan:<p>> [--write]` | Compare or generate a parent catalog. |
| `template L1 \| L2 \| L3 \| PLAN \| WORK` | Print the layer template. |

For multi-session handoffs, long-term milestone plans, and declared-vs-actual impact checks, load the `noema-docs-work` skill.

Read the final count from lint. With `--strict`, exit 1 means there are findings. For `list`, `show`, and `impact`, exit 1 means that a target ID was absent. Exit 2 means the command was unavailable. Read the `unavailable:` line.

## Set up a project

```text
IF the task requests setup:
    WRITE .noema-docs.json in the project root as references/format.md shows
    IF the project has a spec:
        KEEP legacy documents unless the task requests conversion
        CHECK their child links and code routes
    ELSE:
        WRITE template L1 to the config l1 path
        WRITE template L2 to each domain index.md
        REPLACE all <fill: markers
        RUN catalog <domain> --write for each domain
        RUN catalog l1 --write
    ADD the project instruction below to AGENTS.md and CLAUDE.md
    RUN lint --all
```

> Before you change code or spec files, load the noema-docs skill. Run `impact` on the paths. After each change, run `lint --changed <base branch>`.

## Look up

```text
IF you know the target:
    RUN show <target>
ELSE:
    RUN list
    RUN list <domain>
    RUN show <domain>/<feature>
READ the applicable L1, L2, and L3 text with the routed code
```

## Before a code change

```text
RUN impact <paths>
FOR EACH owner:
    RUN show <owner>
    IF show names a command for parent Invariants:
        RUN that command
READ the routed code
IF the existing code already breaks an Invariant:
    READ the code and its Git history
    IF they show that the code is the intended behavior:
        EDIT the Invariant to agree with the code
        REPORT the old -> new contract change
    ELSE:
        ASK the user: "<file:line> does <behavior>. Is that intended?"
        DO NOT rely on that Invariant
IF your change would break an Invariant:
    IF the task needs that behavior change:
        EDIT the Invariant in the same change
        RUN impact <feature> --depth all
        INSPECT each dependent contract
        REPORT the old -> new contract change
    ELSE:
        CHOOSE a design that keeps the Invariant
```

Edit a feature spec only when the change meets one of these conditions.

1. It adds, removes, or renames a Surface name.
2. It changes an Invariant or Non-goal, or adds a promise that a consumer relies on.
3. It changes `Uses:`.
4. It puts code or tests outside the current `Code:` or `Tests:` routes.

```text
BEFORE you write a permanent test:
    NAME the Invariant, Surface entry, or task or bug requirement it protects
    NAME a code change that breaks the promise and makes the test fail
    IF you cannot name both:
        DO NOT write the test
    USE the owner's Tests: paths and Test seam:
    SIZE the test like neighboring tests
    DO NOT add a production guard just to reach an impossible test case
IN the final report:
    LIST each new test with the promise it protects
```

## Write a feature

```text
RUN new <domain>/<name> --title T --summary S
REPLACE the <fill: markers with the consumer, goal, and non-goals
FIND public names in this order:
    READ the skills that consumers can load
    READ the commands in --help
    EXCLUDE hidden commands, including those declared with SUPPRESS
    READ the callables that external callers use
WRITE one Surface line per public name as "- `<name>` — <consumer outcome>"
IF the feature has no public name:
    WRITE None. in Surface
FOR EACH candidate Invariant:
    KEEP it only if all three tests pass:
        A consumer relies on the promise
        A consumer can observe whether the promise holds at the public boundary
        A break causes harm that the consumer can identify
    STATE the harm with Why:
    PUT project-wide and domain-wide promises in L1 and L2, respectively
WRITE Uses:, Code:, Tests:, and Test seam:
IF several features use a file AND no single feature owns it:
    ROUTE the file through the Code: of the domain only
```

Keep option tables, exit-code lists, output wording, and internal steps out of Invariants. Keep option tables and nested text out of Surface. Use CLI help for detailed options.

## Change a feature

```text
IF a spec-edit trigger applies:
    EDIT the affected sections only
    IF the Summary changes:
        RUN catalog <domain> --write
    IF a consumer promise or Uses: changes:
        RUN impact <feature> --depth all
        READ and check each affected contract
```

## Rename, move, or divide a feature

```text
RUN impact <old feature> --depth all before the edit
FIND links to the old path and anchors
MOVE each public name, promise, and route to its owner
UPDATE Uses: and links to the new targets
RUN catalog <domain> --write for each affected domain
IF a domain changes:
    RUN catalog l1 --write
```

## After each edit

```text
RUN lint --changed <base branch>
FOR EACH finding:
    FIX it, also when it is outside the task scope (skip another session's unrelated WIP work document unless asked)
    IF the catalog differs:
        RUN catalog <parent> --write
FOR EACH feature that lint lists under "code changed, spec unchanged":
    COMPARE the code change with the Surface, Invariants, Non-goals, and Uses: of the feature
    IF a spec-edit trigger applies:
        EDIT the spec
    ELSE:
        REPORT "no contract change" for the feature
REPORT the spec changes that you made outside the task scope
AFTER you merge a branch, OR IF lint prints "no changed paths":
    RUN lint --all
```

## Rules

- Keep generated rows between the catalog markers. Change child titles or summaries at the source and run `catalog --write`.
- Use `Uses:` to state relations. Keep spec IDs and spec paths out of code and tests.
- Use ASD-STE100 where possible. Use active voice, one meaning per term, and one instruction per sentence. Use capital keywords and indentation for procedures.

## Limits

The tool checks structure, routes, and links. A result of 0 findings does not show that a spec agrees with its code. Read the code and verify consumer behavior to check the truth of an Invariant. A `Uses:` relation needs a live L3 target. Domain routes can cover code before an L3 exists. The tool reads local files and Git metadata. It does not run tests or use the network.
