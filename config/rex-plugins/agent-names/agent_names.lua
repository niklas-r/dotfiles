-- agent-names for Rex: `agent_names_reroll` gives the block's agent a new name.
-- Load from init.lua with dofile; naming on agent start is done by bin/whoami.
local dir = debug.getinfo(1, "S").source:match("^@?(.*)/[^/]*$")

rex.action{
  name = "agent_names_reroll",
  title = "Agent Names: Reroll",
  description = "Give the focused agent a new random name (its block label).",
  run = function(ctx)
    local r, err = rex.exec({ "python3", dir .. "/bin/reroll", ctx.block_id })
    if r == nil then error(err, 0) end
    if not r.ok then error("agent-names reroll: " .. r.stderr, 0) end
    return { name = (r.stdout:gsub("%s+$", "")) }
  end,
}
