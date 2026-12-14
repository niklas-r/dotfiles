# agent-names

Gives each Rex agent block (Claude, opencode, ...) a unique human name from
`names.json`, each with a short personality: a speaking voice, never an
attitude toward work. The name becomes the block's Rex label, and other agents
in any Rex session can message it with `bin/send jerry "..."`.

## How it works

- `bin/whoami`, run inside an agent block (it reads `REX_BLOCK`), labels the
  block with a name if its label is not one yet, then prints the identity for
  the agent to adopt. Agent start hooks call it (Claude `SessionStart`, the
  opencode injector). Codex blocks get a name only through reroll.
- Names are picked at random from those not in use. When all are taken it
  falls back to `jerry-2`, `skye-3`, ...
- Assignments are kept in `$XDG_STATE_HOME/rex-plugins/agent-names/assignments.json`
  (default `~/.local/state/...`), keyed by block id. Rex block ids survive
  moves, so an agent restarted in the same block gets its old name back.
  Entries for closed blocks are dropped on each assignment. whoami and reroll
  hold `.assignments.lock` while they update the file; with `--wait` whoami
  waits at most that long for it.
- Action `agent_names_reroll` (`agent_names.lua`) gives the focused block a new
  random name: `rex do agent_names_reroll -b BLOCK`, or `cmd+l>n`.

## Install

`~/.config/rex/init.lua` loads the action with
`pcall(dofile, ".../rex/local-plugins/agent-names/agent_names.lua")`; then
`rex config reload`. A load error is printed to `rex config check` and
`rex server logs`, and the rest of init.lua still loads. Requires `python3` (stdlib only; 3.9+).

## whoami

```
You are Jerry (Rex block label: jerry). Personality: ... Message another agent with: /abs/path/bin/send NAME "..." (names: /abs/path/bin/whoami --list).
Scope: your personality is a light running gag for your chat replies to the user only: ...
```

The second line is always printed. The personality may only colour the tone
of chat replies to the user. It must not change reasoning, accuracy,
thoroughness, decisions, code, commit messages, docs, or messages to other
agents, and is dropped whenever it would hurt clarity.

- `whoami --list` lists every named block with its personality, followed by
  the same scope note.
- `whoami --wait SECONDS` limits each `rex` call to SECONDS. On failure or
  outside a Rex block it prints nothing and exits 0, for use in hooks.
- Without `--wait`, it exits non-zero outside a Rex block or when `rex` fails.

## send

`bin/send NAME MESSAGE...` looks NAME up in `assignments.json`, types MESSAGE
into that block and presses Enter. It targets the block as
`rex send -s BLOCK_ID -b BLOCK_ID`, because Rex resolves a bare `-b LABEL`
only in the caller's session. It exits non-zero with an error when no agent
has the name or its block is gone.

## Editing names

`names.json` is a list of `{ "name": "Jerry", "flair": "..." }`. A flair
describes a voice or way of speaking ("talks like a 1940s radio announcer"),
never an attitude toward work (no pessimists, reckless or lazy types, or
contrarians). The agent name is the lowercased `name`, so it must match
`[a-z][a-z0-9_-]{0,31}` once lowercased, must be unique, and must not contain
`-` (reserved for the `-2` suffix). Run the tests after editing:

```bash
python3 -m unittest discover -s tests -v
```
