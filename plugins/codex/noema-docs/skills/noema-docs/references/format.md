# Form noema-docs/3

## Config

Put `.noema-docs.json` in the project root. Use these keys only.

| Key | Value |
| --- | --- |
| `l1` | Required non-empty relative path to the project spec. |
| `domains` | Required non-empty relative path to the domains folder. |
| `code` | Optional list of non-empty relative folder paths. The default is an empty list. |

All paths must stay inside the project root.

```json
{"l1":"docs/project.md","domains":"docs/domains","code":["src"]}
```

## Document identity

Use `l1` for the project spec. Use `<domain>` for `<domains>/<domain>/index.md`. Use `<domain>/<feature>` for `<domains>/<domain>/<feature>.md`. Each name matches `[a-z0-9]+(?:-[a-z0-9]+)*`. The feature name `index` is reserved for L2. Nested Markdown files are outside the catalog.

Start with an H1 title. Put `Form: noema-docs/3` and a one-sentence `Summary:` on separate lines under the first H2. Use each H2 from the layer template once and in order.

| Layer | H2 sections in order |
| --- | --- |
| L1 | Purpose and scope, Invariants, Domains, Terms |
| L2 | Purpose and boundary, Invariants, Features |
| L3 | Purpose and boundary, Surface, Invariants, Relations, Code and verification |

## Content

- In L1, describe project purpose and scope. State `Non-goals:`. In Terms, use a table, bullets, or `None.`.
- In L2, state what the domain owns and excludes. Put `Code:` in Purpose and boundary.
- In L3, state the consumer, the goal, and `Non-goals:`. In Surface, use one line per public name in the form ``- `<name>` — <consumer outcome>``, or write `None.`. Use one clause for each outcome. Keep all other content out of Surface.
- In every Invariants section, write `None.` or top-level bullets. Give each bullet a non-empty `Why:` reason inline or on an indented continuation. Keep headings and fenced blocks out of Invariants.
- In L3 Relations, write one line such as `Uses: core/store, io/parse.` or `Uses: none.`. Each target must be a live L3 other than the source. Keep other prose out of Relations.
- In L3 Code and verification, use only `Code:`, `Tests:`, and `Test seam:`. Name the test entry point and the observable result in one sentence, or write `Test seam: None.`.

A route field uses comma-separated backticked paths or globs, relative to the project root. For example, ``Code: `src/store.py`, `src/cache/**`.`` Each pattern must match a file. The optional terminal period is outside the backticks. A `*` stays within one segment. A `**` segment matches zero or more segments. `Code:` also accepts `none (planned)` and `unknown`. `Tests:` also accepts `none`.

## Catalog

Place one pair of these marker lines in L1 Domains or L2 Features.

```markdown
<!-- noema-docs:catalog -->
| Domain | Summary |
| --- | --- |
<!-- /noema-docs:catalog -->
```

Use `Feature` instead of `Domain` at L2. Run `catalog <parent> --write` to write rows. The tool sorts by relative link, escapes pipes in titles and summaries, and uses `-` for an absent child summary.

## Routing and compatibility

`impact` uses L3 Code and Tests first, then L2 Code. Its default reverse relation depth is 1. Use a single revision to include working-tree and untracked changes. Use a commit range to use Git diff paths only. Run the tool against the end state whose specs you want to read.

Changed-path lint scopes checks to changed specs, their parent catalogs, route owners, and consumers of deleted or renamed features. Links into that scope are also checked. R7 uses Code routes for existing changed files under configured code folders. L2-only coverage is reported as a count.

Documents with form 1, form 2, or no form are legacy. The tool skips modern section, item, and fill checks for them. It still reads routes and checks links. A legacy parent without markers needs links to its children. An unknown form needs a corrected form line or a newer plugin.
