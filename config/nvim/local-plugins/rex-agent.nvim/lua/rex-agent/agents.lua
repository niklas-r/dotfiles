-- Pure agent logic. An agent is { id, app, label, state, cwd, same_tab }.
local M = {}

-- Resolve the one agent to target without a picker, or nil when ambiguous:
-- a lone agent, else a lone agent in this block's window.
function M.resolve(list)
  if #list == 1 then return list[1] end
  local in_tab = vim.tbl_filter(function(a) return a.same_tab end, list)
  if #in_tab == 1 then return in_tab[1] end
  return nil
end

function M.display(agent)
  return string.format("%s · %s · %s · %s", agent.app, agent.label, agent.state, vim.fn.fnamemodify(agent.cwd, ":t"))
end

-- Text as the terminal expects a paste: wrapped in bracketed-paste markers
-- when the program enabled that mode, else newlines become carriage returns.
function M.encode_paste(text, bracketed)
  if bracketed then
    local n
    repeat text, n = text:gsub("\27%[201~", "") until n == 0
    return "\27[200~" .. text .. "\27[201~"
  end
  return (text:gsub("\n", "\r"))
end

return M
