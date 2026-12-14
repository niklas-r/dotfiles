# annotate

Comment on terminal selections, then copy them as Markdown or hand them to an agent. Rex port of
herdr-annotate (Lite).

| Key | Action |
| --- | --- |
| `ctrl+s>e` | `annotate_capture`: copy the selection (`pane.copy`), open a floating nvim for the comment |
| `ctrl+s>y` | `annotate_copy`: Markdown of all annotations to the clipboard (`archive=true` archives) |
| `ctrl+s>shift+v` | `annotate_paste`: paste into this pane's agent prompt, then archive |
| `ctrl+s>shift+s` | `annotate_send`: paste and press enter, then archive |
| `ctrl+s>m` | `annotate_manage`: list, jump to pane, edit, copy, delete, archived sets |

- The comment is written in a floating nvim (`bin/annotate edit DRAFT`, via `session.new_layer`) on a draft: the
  selection quoted, a marker line, then the comment. `:wq` stores everything after the marker; an empty comment or
  `:cq` cancels. Manager "Edit comment" opens the same float prefilled. If storing fails, the draft stays in
  `<store>/drafts/` and its path is printed. `$EDITOR` is used only if it is nvim or vim. `annotate_capture` takes an optional `text` arg that skips the
  selection copy (untested).
- Paste and send need the pane's `program_status` root record to be `idle` or `done` and its
  owner to still be the foreground process; otherwise nothing is sent or archived.
- Capture comments on the live selection (`pane.copy` into an emptied clipboard, polled ~0.25s),
  else on the clipboard, else on nothing; a failed `pane.copy` falls back to the clipboard. The previous text
  clipboard is restored. An annotation without text exports as just the `> ` comment.
- Store: `${XDG_STATE_HOME:-~/.local/state}/rex-annotate/`, `annotations.jsonl` (active, oldest
  first) and `archives.jsonl` (one archived set per line). Writes are temp file plus rename.
- Markdown follows herdr-annotate: one-line selections quoted inline, multi-line selections fenced
  with a fence longer than any backtick run, comments as `> ` lines. Control characters are
  stripped from selections.

Logic is in `annotate.py` (stdlib only), the CLI in `bin/annotate`.
Tests: `python3 -m unittest discover -s tests`.
