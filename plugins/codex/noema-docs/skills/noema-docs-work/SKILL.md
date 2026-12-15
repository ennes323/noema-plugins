---
name: noema-docs-work
description: Use when you plan long-term milestones, start or resume multi-session work, declare planned impact, compare actual changes against declared scope, or hand off work in a project with .noema-docs.json work configured.
---

# noema-docs-work

Work documents declare planned impact (`Affects:`, `Paths:`, and contract changes) and handoff state (`Decisions`, `Next`, `Open questions`, `Verification`) separately from L1–L3 contracts.

A Work document states intent and progress. It never authorizes breaking an L1–L3 Invariant. Follow `noema-docs` before changing code or specs.

| Kind | Path | ID | Role |
| --- | --- | --- | --- |
| Plan | `<work>/<plan>/index.md` | `plan:<plan>` | Long-term goal, Non-goals, and milestone catalog |
| Milestone Work | `<work>/<plan>/<item>.md` | `work:<plan>/<item>` | One milestone under a Plan |
| Standalone Work | `<work>/<item>.md` | `work:<item>` | One independent task without a Plan |

## Commands

Run `python3 <skill>/../noema-docs/scripts/noema_docs.py <command>` from the project root. Read [the format](../noema-docs/references/format.md) for field syntax and rules.

| Command | Use |
| --- | --- |
| `list work:` | List all Plans and Works with derived Plan status and Work status. |
| `list plan:<plan>` | List one Plan and its milestones. |
| `show plan:<plan> \| work:<id>` | Read a Plan summary or a Work card with handoff notes. |
| `impact plan:<plan> \| work:<id> [--depth N \| --depth all]` | Expand declared `Affects:` and `Paths:` into owners and reverse `Uses:` dependents. |
| `impact plan:<plan> \| work:<id> --changed BASE [--depth N \| --depth all]` | Compare actual diff against declared `Affects:` and `Paths:` (`matched`, `undeclared`, `untouched`). |
| `new plan:<plan> --title T --summary S` | Create `<work>/<plan>/index.md`. |
| `new work:<plan>/<item> --title T --summary S` | Create a milestone Work and update its parent Plan catalog. |
| `new work:<item> --title T --summary S` | Create a standalone Work. |
| `catalog plan:<plan> [--write]` | Compare or update the milestone catalog of a Plan. |
| `lint <target...> \| --changed BASE [--strict]` | Check form, catalog, `Affects:`, `Depends on:` (including cycles), links, and `Paths:`. |
| `template PLAN \| WORK` | Print the Plan or Work template. |

## Create a work item or plan

```text
IF the task spans multiple milestones:
    RUN new plan:<plan> --title T --summary S
    REPLACE all <fill: markers in <work>/<plan>/index.md
    FOR EACH milestone:
        RUN new work:<plan>/<item> --title T --summary S
        SET Status: active for the current milestone and planned for later milestones
        SET Depends on:, Affects:, Paths:, and Contract changes
        REPLACE all <fill: markers in <work>/<plan>/<item>.md
    RUN impact plan:<plan> --depth all
    RUN lint plan:<plan> work:<plan>/<item>... --strict
ELSE:
    RUN new work:<item> --title T --summary S
    SET Status: active, Affects:, Paths:, and Contract changes
    REPLACE all <fill: markers
    RUN impact work:<item> --depth all
    RUN lint work:<item> --strict
READ the affected L1, L2, and L3 contracts before editing code
```

## Resume a session

```text
RUN list work:
RUN show <target>
RUN impact <target>
IF the working tree or branch already has changes against <base branch>:
    RUN impact <target> --changed <base branch>
    INSPECT undeclared and untouched items
READ the affected L1, L2, and L3 contracts before editing code
```

## Hand off before ending a session

```text
IF actual changes went outside Affects: or Paths::
    UPDATE Affects:, Paths:, and Contract changes to match the real scope
UPDATE Status: (planned | active | blocked | done)
UPDATE Handoff: Decisions, Next, Open questions, and Verification (revision, local changes, checked, not checked)
IF the work is tracked in Git:
    RUN lint --changed <base branch>
ELSE:
    RUN lint <id> --strict
```

Do not edit another session's unrelated WIP Work document unless the task asks for it. If `impact` reports a `related work` item for paths you are about to change, read it with `show` before editing so you do not conflict with ongoing work.

## Close and clean up

```text
UPDATE L1–L3 specs for every contract change per noema-docs
IF closing a milestone under an ongoing Plan:
    SET Status: done
    RUN lint --changed <base branch>
IF closing a standalone Work or a finished Plan:
    CHECK that deletion is authorized and that any history to preserve is already recoverable in Git (not uncommitted or gitignored)
    IF authorized and safe to remove:
        DELETE only the standalone Work file, or only the Plan's own index and milestone files and then the empty Plan directory
    ELSE:
        SET Status: done and keep the document
    RUN lint --changed <base branch>
```

## Limits and boundaries

- Single-revision `--changed` detects tracked changes and untracked non-ignored files in the current checkout; cross-worktree handoff requires committing the Work documents. Gitignored work files are invisible to `--changed` and must be linted by explicit ID.
- Offline `impact` sees only the current checkout. It cannot see unmerged Work documents on other branches.
- Work documents do not assign agents, hold locks, or check parallel write conflicts. Use `noema-orchestrate` when orchestrating parallel agents, and do not copy `Paths:` globs directly into `noema-plan/1` `write_paths`.
