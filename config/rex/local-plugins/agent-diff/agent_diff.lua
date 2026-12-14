-- agent-diff for Rex: `agent_diff_pick` asks for a scope in the command palette,
-- then opens nvim CodeDiff for the block's agent in a new `diff` window.
-- `rex do agent_diff_pick scope=3 -b BLOCK` skips the question.
local dir = debug.getinfo(1, "S").source:match("^@?(.*)/[^/]*$")

local scopes = {
  { id = "1", title = "Changes from this session" },
  { id = "2", title = "Changes vs base" },
  { id = "3", title = "Uncommitted changes" },
}

rex.action{
  name = "agent_diff_pick",
  title = "Agent Diff: Open CodeDiff…",
  description = "Diff what the focused agent changed, in nvim CodeDiff.",
  args = { scope = "string?" }, -- 1 session, 2 vs base, 3 uncommitted
  run = function(ctx, args)
    local scope = args.scope
    if not scope then
      local why
      scope, why = rex.ui.pick{ title = "Agent diff", items = scopes }
      if scope == nil then
        if why ~= "cancelled" then error("agent-diff: no scope picked (" .. why .. ")", 0) end
        return
      end
    end
    local argv = { "python3", dir .. "/bin/open", scope, ctx.block_id }
    if ctx.session_id then table.insert(argv, ctx.session_id) end
    local r, err = rex.exec(argv)
    if r == nil then error(err, 0) end
    if not r.ok then error(r.stderr, 0) end
    -- A CLI-created window becomes active in the session, but the app keeps showing its tab.
    local window_id = r.stdout:match("window:%S+")
    if window_id and ctx.client_id then
      rex.client.queue("session.select", { session_id = ctx.session_id, window_id = window_id })
    end
  end,
}
