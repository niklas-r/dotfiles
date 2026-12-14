-- agent-names (reroll the focused agent's name) and agent-diff (CodeDiff of what it changed).
-- A plugin that fails to load is skipped; its error is printed to `rex config check` and `rex server logs`.
local plugin_dir = os.getenv("HOME") .. "/dotfiles/config/rex-plugins/"

local function load(file)
	local ok, err = pcall(dofile, plugin_dir .. file)
	if not ok then
		print("rex-plugins: " .. tostring(err))
	end
	return ok
end

if load("agent-names/agent_names.lua") then
	rex.bind("ctrl+s>shift+n", "agent_names_reroll")
end
if load("agent-diff/agent_diff.lua") then
	rex.bind("ctrl+s>d", "agent_diff_pick")
end
