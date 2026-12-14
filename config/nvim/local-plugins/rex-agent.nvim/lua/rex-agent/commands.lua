-- :RexAgent user command with scoped subcommands (comment/list/send/submit/ref)
-- and completions.
local M = {}

local subcommands = { "comment", "list", "send", "submit", "ref" }

-- Idempotent: delete-then-create also replaces lazy.nvim's `cmd` placeholder.
function M.register()
  pcall(vim.api.nvim_del_user_command, "RexAgent")
  vim.api.nvim_create_user_command("RexAgent", function(opts)
    require("rex-agent.commands").run(opts)
  end, {
    nargs = "?",
    range = true,
    desc = "rex-agent: comment, list, send, or submit code annotations; reference a line range",
    complete = function(arg_lead, cmdline)
      return require("rex-agent.commands").complete(arg_lead, cmdline)
    end,
  })
end

-- Complete the subcommand word only; the cmdline anchor skips any range
-- prefix (:'<,'>, :5,10) and stops after a full subcommand.
function M.complete(arg_lead, cmdline)
  local _, after = cmdline:find("RexAgent%s+", 1)
  if not after then
    return {}
  end
  local lead = cmdline:sub(after + 1)
  if not lead:match("^%w*$") then
    return {}
  end
  return vim.iter(subcommands)
    :filter(function(s) return vim.startswith(s, lead) end)
    :totable()
end

-- Dispatch a subcommand; `comment` and `ref` honor the command range (cursor
-- line by default, or :'<,'>/:5,10 when given).
function M.run(opts)
  local ra = require("rex-agent")
  local sub = opts.fargs[1]
  if sub == "comment" then
    ra.comment_range(opts.line1, opts.line2)
  elseif sub == "ref" then
    ra.ref_range(opts.line1, opts.line2)
  elseif sub == "list" then
    ra.list_comments()
  elseif sub == "send" then
    ra.send_all({ submit = false })
  elseif sub == "submit" then
    ra.send_all({ submit = true })
  else
    vim.notify(
      string.format("RexAgent: unknown subcommand %q (expected: %s)", sub or "", table.concat(subcommands, ", ")),
      vim.log.levels.ERROR,
      { title = "rex-agent" }
    )
  end
end

return M
