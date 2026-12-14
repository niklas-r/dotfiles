-- nvim-pane for Rex: `nvim_pane_toggle` shows/hides a side pane attached to one headless nvim per window;
-- `nvim_pane_open` picks a git-changed file and opens it there.
local dir = debug.getinfo(1, "S").source:match("^@?(.*)/[^/]*$")

local function helper(ctx, ...)
  local argv = { "python3", dir .. "/bin/nvim-pane", ... }
  if ctx.session_id then table.insert(argv, ctx.session_id) end
  local r, err = rex.exec(argv)
  if r == nil then error(err, 0) end
  if not r.ok then error(r.stderr, 0) end
  return r.stdout
end

rex.action{
  name = "nvim_pane_toggle",
  title = "Nvim Pane: Toggle",
  description = "Show or hide the nvim side pane of this window.",
  run = function(ctx)
    helper(ctx, "toggle", ctx.block_id)
  end,
}

rex.action{
  name = "nvim_pane_open",
  title = "Nvim Pane: Open changed file…",
  description = "Pick a git-changed file and open it in the nvim side pane.",
  run = function(ctx)
    local out = helper(ctx, "files", ctx.block_id)
    local root = out:match("^([^%z]*)%z")
    local items, lines = {}, {}
    for path, stats, line in out:sub(#root + 2):gmatch("([^%z]+)%z([^%z]*)%z(%d+)%z") do
      table.insert(items, { id = path, title = path, subtitle = stats })
      lines[path] = line
    end
    if #items == 0 then error("no git changes in " .. root, 0) end
    local path, why = rex.ui.pick{ title = "Changed files", items = items }
    if path == nil then
      if why ~= "cancelled" then error("nvim-pane: no file picked (" .. why .. ")", 0) end
      return
    end
    helper(ctx, "open", ctx.block_id, root, path, lines[path])
  end,
}
