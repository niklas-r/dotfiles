# agent-diff

Opens a CodeDiff view in nvim of what the focused Rex agent block changed.

## How it works

- Action `agent_diff_pick` (`agent_diff.lua`, bound to `cmd+l>d`) asks for the
  scope with `rex.ui.pick` in the command palette, then runs
  `bin/open SCOPE BLOCK SESSION`. `rex do agent_diff_pick scope=3 -b BLOCK`
  skips the question.

| Key | Scope | CodeDiff args |
|---|---|---|
| 1 | Changes from this session | snapshot ref, else last commit before the agent started |
| 2 | Changes vs base | `<default branch>...` |
| 3 | Uncommitted changes | `HEAD` |

- Repo is the cwd of the block's foreground process
  (`rex block call -b BLOCK process`). The `diff` window starts nvim in it, and
  CodeDiff finds the repo from nvim's cwd. No `--repo` is passed, because
  CodeDiff runs it through `vim.fn.expand`, which would rewrite `%`, `#`, `$`
  and `~` in the path.
- Snapshot: `bin/snapshot [BLOCK]` (default `$REX_BLOCK`) commits the tracked
  working tree (staged and unstaged edits) with a temp index, so the real
  index and worktree stay untouched, and stores it as
  `refs/agent-diff/<block id>_<agent pid>`. An existing ref is kept. Refs older
  than 14 days are pruned when a new one is created. Call it once the agent
  runs, e.g. from a SessionStart hook. Files untracked at that point still
  show as new.
- Fallback for scope 1 without a snapshot: the agent process start time
  (`ps -o etime=`).
- Default branch: `origin/HEAD`, else the first of `test`, `main`, `master`.
- Target: a new `diff` window runs `nvim -c 'CodeDiff --exit-on-close ...'`,
  so the window closes with nvim.
- Errors (no git repo, no base) fail the action, which Rex reports.

Pure logic is in `agent_diff.py`; rex/git calls are in `runner.py`.
Tests: `python3 -m unittest discover -s tests`.

## Install

`~/.config/rex/init.lua` loads the action with
`pcall(dofile, ".../rex/local-plugins/agent-diff/agent_diff.lua")`; then
`rex config reload`. A load error is printed to `rex config check` and
`rex server logs`, and the rest of init.lua still loads. Requires `python3` (stdlib only; 3.9+), `git`, and nvim
with codediff.nvim.
