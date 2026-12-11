---
name: noema-roster
description: Use only when the owner requests to list, declare, change, or remove agent profiles.
---

# noema-roster

```text
IF the owner did not request a profile operation:
    STOP
MAP owner request TO one command in the command table
FOR EACH missing required value:
    ASK owner FOR value
IF a required value is missing:
    STOP
DO NOT GUESS missing values
RUN scripts/roster.py WITH selected command and owner values
SHOW script output
DO NOT READ, WRITE, OR VALIDATE roster.json directly
```

All commands use `scripts/roster.py` relative to this skill directory.

| Owner request | Command | Required values |
|---|---|---|
| List profiles | `list [--head HEAD] [--json]` | none |
| Show a profile | `show <name> [--head HEAD] [--json]` | name |
| Declare a profile | `add <name> [--head HEAD] --route R --model M [--provider P] [SETTING]... [--note TEXT]` | name, route, model; provider for `t3` |
| Change a profile | `set <name> [--head HEAD] [--route R] [--model M] [--provider P] [SETTING]... [--unset KEY]... [--note TEXT]` | name, at least one change |
| Remove a profile | `remove <name> [--head HEAD]` | name |

Installed native plugins read `~/.noema/orchestrate/heads/<head>/roster.json` when it exists, fall back to `~/.noema/orchestrate/roster.json` on reads, and write to `~/.noema/orchestrate/heads/<head>/roster.json` (forking from `~/.noema/orchestrate/roster.json` on the first write when the override is absent).
Pass `--head <head>` with a name matching `[a-z0-9][a-z0-9-]{0,31}` to target a specific head explicitly.
Pass `--head default` to read or write `~/.noema/orchestrate/roster.json` directly.
`--head` can appear before or after the command.

Routes are `claude-native`, `codex-native`, and `t3`; native routes require an empty provider.
The first `=` in a setting argument separates the key and value.

| Setting option | Stored value |
|---|---|
| `--setting KEY=VALUE` | String, unchanged |
| `--setting-bool KEY=VALUE` | Boolean; `true` or `false` |
| `--setting-int KEY=VALUE` | Integer; `-?(0\|[1-9][0-9]*)` |
| `--unset KEY` | Remove an existing setting with `set` |

Setting keys contain a non-whitespace character; each key occurs once per command.
