-- Herdr (prefix ctrl+s)
rex.bind("ctrl+s>ctrl+s", "pane.send_key", { key = "ctrl+s" })
rex.bind("ctrl+s>s", "pane.split", { direction = "down" })
rex.bind("ctrl+s>v", "pane.split", { direction = "right" })
rex.bind("ctrl+s>shift+s", "client.settings")

-- WezTerm (leader cmd+l)
rex.bind("pageup", "client.scroll.pages", { count = -0.5 })
rex.bind("pagedown", "client.scroll.pages", { count = 0.5 })
rex.bind("cmd+l>cmd+l", "pane.send_key", { key = "cmd+l" })
rex.bind("cmd+l>space", "client.palette.toggle")
rex.bind("shift+cmd+w", "pane.close")

-- smart-splits: alt+hjkl moves and alt+shift+hjkl resizes across Rex panes and nvim splits.
-- In an nvim pane the key goes to nvim, which hands off to Rex at its edge.
-- The module comes with the nvim plugin, so Lazy updates both sides together.
local ok, smart_splits = pcall(
	dofile,
	os.getenv("HOME") .. "/.local/share/nvim/lazy/smart-splits-backend-rex/rex/lua/smart-splits-rex/init.lua"
)
if ok then
	smart_splits.setup({ resize_amount = 3 })
	for key, direction in pairs({ h = "left", j = "down", k = "up", l = "right" }) do
		rex.bind("alt+" .. key, "smart_splits_focus", { direction = direction, key = "alt+" .. key })
		rex.bind("alt+shift+" .. key, "smart_splits_resize", { direction = direction, key = "alt+shift+" .. key })
	end
else
	for key, direction in pairs({ h = "left", j = "down", k = "up", l = "right" }) do
		rex.bind("alt+" .. key, "pane.focus", { direction = direction })
	end
end

-- agent-names (reroll the focused agent's name) and agent-diff (CodeDiff of what it changed).
-- A plugin that fails to load is skipped; its error is printed to `rex config check` and `rex server logs`.
local rex_plugins = os.getenv("HOME") .. "/dotfiles/config/rex-plugins"
local function load_plugin(file)
	local ok, err = pcall(dofile, rex_plugins .. "/" .. file)
	if not ok then print("rex-plugins: " .. tostring(err)) end
	return ok
end
if load_plugin("agent-names/agent_names.lua") then
	rex.bind("cmd+l>n", "agent_names_reroll")
end
if load_plugin("agent-diff/agent_diff.lua") then
	rex.bind("cmd+l>d", "agent_diff_pick")
end

rex.bind("cmd+l>z", "pane.zoom")
rex.bind("cmd+l>r", "client.mode.enter", { name = "resize_pane_mode" })
rex.bind("cmd+l>shift+m", "client.mode.enter", { name = "move_tab_mode" })

rex.bind("resize_pane_mode/h", "pane.resize", { direction = "left", amount = 1 })
rex.bind("resize_pane_mode/j", "pane.resize", { direction = "down", amount = 1 })
rex.bind("resize_pane_mode/k", "pane.resize", { direction = "up", amount = 1 })
rex.bind("resize_pane_mode/l", "pane.resize", { direction = "right", amount = 1 })
rex.bind("resize_pane_mode/esc", "client.mode.exit")
rex.bind("resize_pane_mode/enter", "client.mode.exit")
rex.bind("move_tab_mode/h", "client.tab.move", { direction = "backward" })
rex.bind("move_tab_mode/j", "client.tab.move", { direction = "backward" })
rex.bind("move_tab_mode/k", "client.tab.move", { direction = "forward" })
rex.bind("move_tab_mode/l", "client.tab.move", { direction = "forward" })
rex.bind("move_tab_mode/esc", "client.mode.exit")
rex.bind("move_tab_mode/enter", "client.mode.exit")

rex.bind("cmd+l>1", "client.tab.goto", { index = 1 })
rex.bind("cmd+l>2", "client.tab.goto", { index = 2 })
rex.bind("cmd+l>3", "client.tab.goto", { index = 3 })
rex.bind("cmd+l>4", "client.tab.goto", { index = 4 })
rex.bind("cmd+l>5", "client.tab.goto", { index = 5 })
rex.bind("cmd+l>6", "client.tab.goto", { index = 6 })
rex.bind("cmd+l>7", "client.tab.goto", { index = 7 })
rex.bind("cmd+l>8", "client.tab.goto", { index = 8 })
rex.bind("cmd+l>9", "client.tab.goto", { index = 9 })

rex.bind("alt+q", "pane.send_key", { key = "alt+q" })
rex.bind("alt+shift+q", "pane.send_key", { key = "alt+shift+q" })
rex.bind("alt+w", "pane.send_key", { key = "alt+w" })
rex.bind("alt+shift+w", "pane.send_key", { key = "alt+shift+w" })
rex.bind("alt+e", "pane.send_key", { key = "alt+e" })
rex.bind("alt+shift+e", "pane.send_key", { key = "alt+shift+e" })
rex.bind("alt+r", "pane.send_key", { key = "alt+r" })
rex.bind("alt+shift+r", "pane.send_key", { key = "alt+shift+r" })
rex.bind("alt+t", "pane.send_key", { key = "alt+t" })
rex.bind("alt+shift+t", "pane.send_key", { key = "alt+shift+t" })
rex.bind("alt+y", "pane.send_key", { key = "alt+y" })
rex.bind("alt+shift+y", "pane.send_key", { key = "alt+shift+y" })
rex.bind("alt+u", "pane.send_key", { key = "alt+u" })
rex.bind("alt+shift+u", "pane.send_key", { key = "alt+shift+u" })
rex.bind("alt+i", "pane.send_key", { key = "alt+i" })
rex.bind("alt+shift+i", "pane.send_key", { key = "alt+shift+i" })
rex.bind("alt+o", "pane.send_key", { key = "alt+o" })
rex.bind("alt+shift+o", "pane.send_key", { key = "alt+shift+o" })
rex.bind("alt+p", "pane.send_key", { key = "alt+p" })
rex.bind("alt+shift+p", "pane.send_key", { key = "alt+shift+p" })
rex.bind("alt+a", "pane.send_key", { key = "alt+a" })
rex.bind("alt+shift+a", "pane.send_key", { key = "alt+shift+a" })
rex.bind("alt+s", "pane.send_key", { key = "alt+s" })
rex.bind("alt+shift+s", "pane.send_key", { key = "alt+shift+s" })
rex.bind("alt+d", "pane.send_key", { key = "alt+d" })
rex.bind("alt+shift+d", "pane.send_key", { key = "alt+shift+d" })
rex.bind("alt+f", "pane.send_key", { key = "alt+f" })
rex.bind("alt+shift+f", "pane.send_key", { key = "alt+shift+f" })
rex.bind("alt+g", "pane.send_key", { key = "alt+g" })
rex.bind("alt+shift+g", "pane.send_key", { key = "alt+shift+g" })
rex.bind("alt+z", "pane.send_key", { key = "alt+z" })
rex.bind("alt+shift+z", "pane.send_key", { key = "alt+shift+z" })
rex.bind("alt+x", "pane.send_key", { key = "alt+x" })
rex.bind("alt+shift+x", "pane.send_key", { key = "alt+shift+x" })
rex.bind("alt+c", "pane.send_key", { key = "alt+c" })
rex.bind("alt+shift+c", "pane.send_key", { key = "alt+shift+c" })
rex.bind("alt+v", "pane.send_key", { key = "alt+v" })
rex.bind("alt+shift+v", "pane.send_key", { key = "alt+shift+v" })
rex.bind("alt+b", "pane.send_key", { key = "alt+b" })
rex.bind("alt+shift+b", "pane.send_key", { key = "alt+shift+b" })
rex.bind("alt+n", "pane.send_key", { key = "alt+n" })
rex.bind("alt+shift+n", "pane.send_key", { key = "alt+shift+n" })
rex.bind("alt+m", "pane.send_key", { key = "alt+m" })
rex.bind("alt+shift+m", "pane.send_key", { key = "alt+shift+m" })

-- iTerm2 (hex codes of one key)
rex.bind("ctrl+2", "pane.send_key", { key = "ctrl+shift+2" })
rex.bind("ctrl+3", "pane.send_key", { key = "esc" })
rex.bind("ctrl+4", "pane.send_key", { key = "ctrl+\\" })
rex.bind("ctrl+5", "pane.send_key", { key = "ctrl+]" })
rex.bind("ctrl+6", "pane.send_key", { key = "ctrl+shift+6" })
rex.bind("ctrl+7", "pane.send_key", { key = "ctrl+shift+-" })
rex.bind("ctrl+8", "pane.send_key", { key = "backspace" })
rex.bind("ctrl+-", "pane.send_key", { key = "ctrl+shift+-" })
