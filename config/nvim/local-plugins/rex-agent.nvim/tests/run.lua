-- Run: nvim --headless -l tests/run.lua
local root = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h")
package.path = root .. "/lua/?.lua;" .. package.path

local prompt = require("rex-agent.prompt")
local agents = require("rex-agent.agents")

local failed = 0
local function eq(name, got, want)
  if vim.deep_equal(got, want) then
    print("ok   " .. name)
  else
    failed = failed + 1
    print("FAIL " .. name .. "\n  got:  " .. vim.inspect(got) .. "\n  want: " .. vim.inspect(want))
  end
end

eq("relpath under cwd", prompt._relpath("/a/b/c.lua", "/a/b"), "c.lua")
eq("relpath trailing slash", prompt._relpath("/a/b/c.lua", "/a/b/"), "c.lua")
eq("relpath sibling prefix", prompt._relpath("/a/bc/c.lua", "/a/b"), "/a/bc/c.lua")
eq("relpath no cwd", prompt._relpath("/a/b/c.lua", ""), "/a/b/c.lua")

eq("ref single", prompt.format_ref({ file = "/a/x.lua", start_line = 3, end_line = 3 }, { cwd = "/a" }), "x.lua:3 ")
eq("ref range", prompt.format_ref({ file = "/a/x.lua", start_line = 3, end_line = 5 }, { cwd = "/b" }), "/a/x.lua:3-5 ")

local items = {
  {
    comment = { file = "/a/x.lua", start_line = 1, end_line = 2, text = "fix" },
    snippet = { "l1", "l2", "l3", "l4" },
  },
  { comment = { file = "/a/y.lua", start_line = 7, end_line = 7, cols = { 4, 9 }, text = "why" }, snippet = { "tok" } },
}
eq("format", prompt.format(items, { header_context = "repo: r, branch: b", cwd = "/a" }), table.concat({
  "Code review comments from my editor (repo: r, branch: b):",
  "",
  "1. x.lua:1-2",
  "   > l1",
  "   > l2",
  "   > l3",
  "   Comment: fix",
  "",
  "2. y.lua:7:5-9",
  "   > tok",
  "   Comment: why",
  "",
  "Please address each comment. Reply with what you changed per item.",
}, "\n"))

eq("paste bracketed", agents.encode_paste("a\nb", true), "\27[200~a\nb\27[201~")
eq("paste plain", agents.encode_paste("a\nb", false), "a\rb")

local one = { id = "1", same_tab = false }
local tab = { id = "2", same_tab = true }
local other = { id = "3", same_tab = false }
eq("resolve single", agents.resolve({ one }), one)
eq("resolve same tab", agents.resolve({ one, tab, other }), tab)
eq("resolve ambiguous", agents.resolve({ one, other }), nil)
eq("resolve two in tab", agents.resolve({ tab, { id = "4", same_tab = true } }), nil)
eq(
  "display",
  agents.display({ app = "claude-code", label = "hank", state = "idle", cwd = "/x/proj" }),
  "claude-code · hank · idle · proj"
)
eq("paste strips end marker", agents.encode_paste("a\27[201~b", true), "\27[200~ab\27[201~")
eq("paste strips nested end marker", agents.encode_paste("a\27[2\27[201~01~b", true), "\27[200~ab\27[201~")

local real_dir = vim.fn.tempname()
vim.fn.mkdir(real_dir, "p")
local link_dir = real_dir .. "-link"
vim.uv.fs_symlink(real_dir, link_dir)
vim.fn.writefile({ "x" }, real_dir .. "/f.lua")
eq("relpath symlinked cwd", prompt._relpath(real_dir .. "/f.lua", link_dir), "f.lua")
eq("relpath symlinked file", prompt._relpath(link_dir .. "/f.lua", real_dir), "f.lua")

-- rex backend against a fake `rex` on PATH
local bin = vim.fn.tempname()
vim.fn.mkdir(bin, "p")
local function fake_rex(script)
  vim.fn.writefile({ "#!/bin/sh", script }, bin .. "/rex")
  vim.fn.setfperm(bin .. "/rex", "rwxr-xr-x")
end
vim.env.PATH = bin .. ":" .. vim.env.PATH
vim.env.REX_BLOCK = "me"
package.loaded["rex-agent.rex"] = nil
local rex = require("rex-agent.rex")

fake_rex([[
case "$*" in
  "block ls --json") echo '{"blocks":[{"block_id":"me","label":"me","window_id":"w"},{"block_id":"a","label":"alpha","window_id":"w"},{"block_id":"n","label":"plain","window_id":"w"},{"block_id":"c","label":"child","window_id":null},{"label":"noid"}]}' ;;
  "block call -b a program_status") echo '{"records":[{"id":"x","state":"error","app":"child"},{"state":"working","app":"claude-code","msg":null}]}' ;;
  "block call -b a process") echo '{"foreground":null}' ;;
  "block call -b n program_status") echo '{"records":null}' ;;
  "block call -b c program_status") echo '{"records":[{"id":"only-child","state":"idle"}]}' ;;
  *) exit 1 ;;
esac
]])
local list = rex.agents()
eq("agents: root record only, null foreground", list, {
  { id = "a", app = "claude-code", label = "alpha", state = "working", cwd = "", same_tab = true },
})

fake_rex('echo \'{"blocks":null}\'')
eq("agents: missing blocks", rex.agents(), {})

fake_rex("sleep 10")
local _, terr = rex.agents()
eq("agents: timeout names command", terr and terr:find("rex block ls --json", 1, true) ~= nil, true)

local two_blocks = [[
  "block ls --json") echo '{"blocks":[{"block_id":"me"},{"block_id":"a","label":"alpha"},{"block_id":"b","label":"beta"}]}' ;;
]]
fake_rex([[
case "$*" in
]] .. two_blocks .. [[
  "block call -b a program_status") echo 7 ;;
  "block call -b b program_status") echo '{"records":[{"state":"idle","app":"x"}]}' ;;
  "block call -b b process") echo '{"foreground":{"cwd":"/p"}}' ;;
  *) exit 1 ;;
esac
]])
eq("agents: malformed reply skips block", rex.agents(), {
  { id = "b", app = "x", label = "beta", state = "idle", cwd = "/p", same_tab = false },
})

fake_rex([[
case "$*" in
]] .. two_blocks .. [[
  "block call -b a program_status") sleep 10 ;;
  "block call -b b program_status") echo '{"records":[{"state":"idle","app":"x"}]}' ;;
  "block call -b b process") echo '{"foreground":null}' ;;
  *) exit 1 ;;
esac
]])
eq("agents: fan-out timeout keeps answered", rex.agents(), {
  { id = "b", app = "x", label = "beta", state = "idle", cwd = "", same_tab = false },
})

-- nvim pane: no own block, window from REX_NVIM_WINDOW
vim.env.REX_BLOCK, vim.env.REX_NVIM_WINDOW = nil, "w"
fake_rex([[
case "$*" in
  "block ls --json") echo '{"blocks":[{"block_id":"a","label":"alpha","window_id":"w"},{"block_id":"b","label":"beta","window_id":"x"}]}' ;;
  "block call -b a program_status"|"block call -b b program_status") echo '{"records":[{"state":"idle","app":"x"}]}' ;;
  *) echo '{"foreground":null}' ;;
esac
]])
eq("agents: pane uses REX_NVIM_WINDOW", vim.tbl_map(function(a) return a.same_tab end, rex.agents()), { true, false })

if failed > 0 then
  vim.cmd("cquit " .. failed)
end
