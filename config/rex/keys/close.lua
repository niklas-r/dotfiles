-- leader x closes the pane; on a tab's last pane it closes the tab, and on a
-- session's last tab it asks, then closes the session.
local function find(view, block_id)
	for _, window in ipairs(view.windows) do
		local panes, here = 0, false
		for _, layer in ipairs(window.layers) do
			for _, block in ipairs(layer.blocks) do
				panes = panes + 1
				here = here or block.block_id == block_id
			end
		end
		if here then
			return panes
		end
	end
end

rex.action({
	name = "close_pane_tab_or_session",
	title = "Close Pane, Tab or Session",
	run = function(ctx)
		local view, err = rex.call("session.view", { session_id = ctx.session_id })
		if view == nil then
			error(err, 0)
		end
		if find(view, ctx.block_id) > 1 then
			return rex.client.queue("pane.close", {})
		end
		if #view.windows > 1 then
			return rex.client.queue("client.tab.close", {})
		end
		local choice = rex.ui.pick({
			title = "Close session " .. view.label .. "?",
			items = { { id = "close", title = "Close session" }, { id = "cancel", title = "Cancel" } },
		})
		if choice == "close" then
			rex.client.queue("session.close", {})
		end
	end,
})

rex.bind("ctrl+s>x", "close_pane_tab_or_session")
