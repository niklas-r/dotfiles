-- Send alt+letter (and alt+shift+letter) to the pane. hjkl belong to navigation.lua.
for key in ("qwertyuiopasdfgzxcvbnm"):gmatch(".") do
	rex.bind("alt+" .. key, "pane.send_key", { key = "alt+" .. key })
	rex.bind("alt+shift+" .. key, "pane.send_key", { key = "alt+shift+" .. key })
end

-- iTerm2 (hex codes of one key)
local remaps = {
	["ctrl+2"] = "ctrl+shift+2",
	["ctrl+3"] = "esc",
	["ctrl+4"] = "ctrl+\\",
	["ctrl+5"] = "ctrl+]",
	["ctrl+6"] = "ctrl+shift+6",
	["ctrl+7"] = "ctrl+shift+-",
	["ctrl+8"] = "backspace",
	["ctrl+-"] = "ctrl+shift+-",
}
for from, to in pairs(remaps) do
	rex.bind(from, "pane.send_key", { key = to })
end
