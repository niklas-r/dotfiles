-- agent-names (reroll the focused agent's name), agent-diff (CodeDiff of what it changed),
-- nvim-pane (cmd+e nvim side pane, cmd+o changed-file picker) and annotate (ctrl+s>e/y/shift+v/shift+s/m).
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
if load("annotate/annotate.lua") then
	rex.bind("ctrl+s>e", "annotate_capture")
	rex.bind("ctrl+s>y", "annotate_copy")
	rex.bind("ctrl+s>shift+v", "annotate_paste")
	rex.bind("ctrl+s>shift+s", "annotate_send")
	rex.bind("ctrl+s>m", "annotate_manage")
end
