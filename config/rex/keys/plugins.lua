-- agent-names (reroll the focused agent's name), agent-diff (CodeDiff of what it changed)
-- and nvim-pane (cmd+e nvim side pane, cmd+o changed-file picker).
-- A plugin that fails to load is skipped; its error is printed to `rex config check` and `rex server logs`.
local plugin_dir = os.getenv("HOME") .. "/.config/rex/local-plugins/"

local function load(file)
	local ok, err = pcall(dofile, plugin_dir .. file)
	if not ok then
		print("local-plugins: " .. tostring(err))
	end
	return ok
end

if load("agent-names/agent_names.lua") then
	rex.bind("ctrl+s>r", "agent_names_reroll")
end
if load("agent-diff/agent_diff.lua") then
	rex.bind("ctrl+s>d", "agent_diff_pick")
end
if load("nvim-pane/nvim_pane.lua") then
	rex.bind("cmd+e", "nvim_pane_toggle")
	rex.bind("cmd+o", "nvim_pane_open")
end
