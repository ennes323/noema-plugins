# Form noema-docs/3

## Config

Put `.noema-docs.json` in the project root. Use these keys only.

| Key | Value |
| --- | --- |
| `l1` | Required non-empty relative path to the project spec. |
| `domains` | Required non-empty relative path to the domains folder. |
| `code` | Optional list of non-empty relative folder paths. The default is an empty list. |
| `work` | Optional non-empty relative path to the plans and work folder. Requires plugin 0.4.0 or later. Must not overlap `l1`, `domains`, or `code`. |

All paths must stay inside the project root.

```json
{"l1":"docs/project.md","domains":"docs/domains","code":["src"],"work":"docs/work"}
```

## Document identity

Use `l1` for the project spec. Use `<domain>` for `<domains>/<domain>/index.md`. Use `<domain>/<feature>` for `<domains>/<domain>/<feature>.md`. When `work` is configured, use `plan:<plan>` for `<work>/<plan>/index.md`, `work:<plan>/<item>` for `<work>/<plan>/<item>.md`, and `work:<item>` for `<work>/<item>.md`. Each name matches `[a-z0-9]+(?:-[a-z0-9]+)*`. The feature or work item name `index` is reserved for L2 and Plan `index.md` files. Nested Markdown files are outside the catalog.

Start with an H1 title. Put `Form: noema-docs/3` and a one-sentence `Summary:` on separate lines under the first H2. Use each H2 from the layer template once and in order.

| Layer | H2 sections in order |
| --- | --- |
| L1 | Purpose and scope, Invariants, Domains, Terms |
| L2 | Purpose and boundary, Invariants, Features |
| L3 | Purpose and boundary, Surface, Invariants, Relations, Code and verification |
| PLAN | Goal and status, Milestones |
| WORK | Goal and status, Planned impact, Handoff |

## Content

- In L1, describe project purpose and scope. State `Non-goals:`. In Terms, use a table, bullets, or `None.`.
- In L2, state what the domain owns and excludes. Put `Code:` in Purpose and boundary.
- In L3, state the consumer, the goal, and `Non-goals:`. In Surface, use one line per public name in the form ``- `<name>` — <consumer outcome>``, or write `None.`. Use one clause for each outcome. Keep all other content out of Surface.
- In every Invariants section, write `None.` or top-level bullets. Give each bullet a non-empty `Why:` reason inline or on an indented continuation. Keep headings and fenced blocks out of Invariants.
- In L3 Relations, write one line such as `Uses: core/store, io/parse.` or `Uses: none.`. Each target must be a live L3 other than the source. Keep other prose out of Relations.
- In L3 Code and verification, use only `Code:`, `Tests:`, and `Test seam:`. Name the test entry point and the observable result in one sentence, or write `Test seam: None.`.
- In PLAN, state the long-term goal and `Non-goals:` under `Goal and status`. Plan status and combined `Affects:` are derived from its milestone children rather than written by hand.
- In WORK, put `Status:` (`planned`, `active`, `blocked`, or `done`), `Summary:`, `Depends on:` (comma-separated Work IDs or `none.`), goal prose, and `Non-goals:` under `Goal and status`. Under `Planned impact`, put `Affects:` (`l1`, domain, or feature IDs, or `none.`), `Paths:` (comma-separated backticked root-relative file paths or globs, or `none.`), and free-form contract-change notes. Domain IDs in `Affects:` cover domain contracts and L2-only files; L3-owned files require their L3 feature ID or a matching `Paths:` entry. Under `Handoff`, keep free-form handoff notes (`Decisions`, `Next`, `Open questions`, `Verification`); `Handoff` must be non-empty when `Status:` is `active` or `blocked`.

A route field uses comma-separated backticked paths or globs, relative to the project root. For example, ``Code: `src/store.py`, `src/cache/**`.`` Each pattern in `Code:` or `Tests:` must match a file. The optional terminal period is outside the backticks. A `*` stays within one segment. A `**` segment matches zero or more segments. `Code:` also accepts `none (planned)` and `unknown`. `Tests:` also accepts `none`. `Paths:` in WORK uses the same backticked syntax and root-boundary check, allows file paths or globs that do not match an existing file yet, rejects directory paths (use `dir/**`), and also accepts `none`.

## Catalog

Place one pair of these marker lines in L1 Domains, L2 Features, or PLAN Milestones.

```markdown
<!-- noema-docs:catalog -->
| Domain | Summary |
| --- | --- |
<!-- /noema-docs:catalog -->
```

Use `Feature` at L2 and `Milestone` at PLAN. Run `catalog <parent> --write` to write rows. The tool sorts by relative link, escapes pipes in titles and summaries, and uses `-` for an absent child summary.

## Routing and compatibility

`impact` uses L3 Code and Tests first, then L2 Code. Its default reverse relation depth is 1. For a code file with only an L2 route, `impact` also lists the features of the domain and their dependents. Use a single revision to include working-tree and untracked changes. The tool then compares with the commit where the current branch left that revision. Use a commit range to use Git diff paths only. If there is no changed path, the output says `no changed paths` and the result is not a check. Run the tool against the end state whose specs you want to read. When `work` is configured, `impact` also shows open WORK documents whose `Affects:` or `Paths:` directly match routed owners or paths; `impact <plan-or-work>` expands declared `Affects:` and `Paths:` of open work items (expanding globs against existing files and noting unmatched patterns with `no match yet:`); and `impact <plan-or-work> --changed BASE` compares declared targets (across all milestones for a PLAN) against changed specs, routed files, and files under configured `code` folders (`matched`, `undeclared`, `untouched`; non-code, non-spec files outside `Paths:` are ignored). WORK `Paths:` never count as code owners for R7.

Changed-path lint scopes checks to changed specs, their parent catalogs, route owners, consumers of deleted or renamed features, changed PLAN/WORK documents, their parent PLAN catalogs, and open WORK documents referencing changed specs or deleted WORK targets. Dependency cycles in `Depends on:` are checked across the full work graph, including `done` items. Completed (`Status: done`) WORK documents keep historical `Affects:` and `Depends on:` entries without live-target failures. Links into that scope are also checked. R7 uses Code routes for existing changed files under configured code folders. L2-only coverage is reported as a count. The `code changed, spec unchanged` list names each feature with changed `Code:` files and an unchanged spec. The list is not a finding, and `--strict` ignores it.

L1–L3 documents with form 1, form 2, or no form are legacy. The tool skips modern section, item, and fill checks for them. It still reads routes and checks links. A legacy parent without markers needs links to its children. PLAN and WORK documents have no legacy mode and must carry `Form: noema-docs/3`. An unknown form needs a corrected form line or a newer plugin.
