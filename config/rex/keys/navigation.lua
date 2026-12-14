-- smart-splits: alt+hjkl moves and alt+shift+hjkl resizes across Rex panes and nvim splits.
-- In an nvim pane the key goes to nvim, which hands off to Rex at its edge.
-- The module comes with the nvim plugin, so Lazy updates both sides together.
local directions = { h = "left", j = "down", k = "up", l = "right" }

local ok, smart_splits = pcall(
	dofile,
	os.getenv("HOME") .. "/.local/share/nvim/lazy/smart-splits-backend-rex/rex/lua/smart-splits-rex/init.lua"
)

if ok then
	smart_splits.setup({ resize_amount = 3 })
	for key, direction in pairs(directions) do
		rex.bind("alt+" .. key, "smart_splits_focus", { direction = direction, key = "alt+" .. key })
		rex.bind("alt+shift+" .. key, "smart_splits_resize", { direction = direction, key = "alt+shift+" .. key })
	end
else
	for key, direction in pairs(directions) do
		rex.bind("alt+" .. key, "pane.focus", { direction = direction })
	end
end
