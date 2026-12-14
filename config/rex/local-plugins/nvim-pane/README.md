# nvim-pane

`cmd+e` shows or hides an nvim side pane; `cmd+o` opens a git-changed file in it.

- One headless nvim per Rex window: `nvim --headless --listen SOCK`, socket
  `${XDG_RUNTIME_DIR:-$TMPDIR}/rex-nvim-pane/<window id>.sock`. The pane is a
  block labelled `nvim-pane` running `nvim --server SOCK --remote-ui`, so
  closing it keeps buffers. `:q` in the pane quits the daemon.
- Every action quits daemons whose window no longer exists.
- Root: cwd of the focused block's foreground process (the daemon's cwd when
  the pane is focused), then its git toplevel.
- `nvim_pane_toggle` never closes a window's last block.
- `nvim_pane_open` lists `git status` changes (no deletions) with `+N -M` or
  `new`, and opens the pick at its first changed line via `:drop` and
  `cursor()` over RPC, then focuses the pane.
- The daemon gets `REX_NVIM_WINDOW`, which loads rex-agent.nvim.

Logic is in `nvim_pane.py` (stdlib only), the CLI in `bin/nvim-pane`.
Tests: `python3 -m unittest discover -s tests`.
