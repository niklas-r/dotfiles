-- WezTerm-style (leader ctrl+s)
rex.bind("pageup", "client.scroll.pages", { count = -0.5 })
rex.bind("pagedown", "client.scroll.pages", { count = 0.5 })
rex.bind("shift+cmd+w", "pane.close")

rex.bind("ctrl+s>ctrl+s", "pane.send_key", { key = "ctrl+s" })
rex.bind("ctrl+s>space", "client.palette.toggle")
rex.bind("ctrl+s>z", "pane.zoom")
rex.bind("ctrl+s>c", "client.tab.new")
rex.bind("ctrl+s>shift+n", "session.new")
rex.bind("ctrl+s>shift+w", "session.rename")
rex.bind("ctrl+s>shift+t", "client.tab.rename")
rex.bind("ctrl+s>s", "pane.split", { direction = "down" })
rex.bind("ctrl+s>v", "pane.split", { direction = "right" })

for i = 1, 9 do
	rex.bind("ctrl+s>" .. i, "client.tab.goto", { index = i })
end

-- Switching tabs and sessions
rex.bind("ctrl+s>w", "pane.go_to")
rex.bind("ctrl+s>a", "pane.view_activity")
rex.bind("ctrl+s>b", "client.sidebar.toggle")
rex.bind("ctrl+s>tab", "client.navigate.back")
rex.bind("ctrl+s>p", "client.tab.previous")
rex.bind("ctrl+s>n", "client.tab.next")
