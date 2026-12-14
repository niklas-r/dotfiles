-- Runs annotate.lua on a Lua 5.1 runtime (luajit) with a stubbed `rex`: usage `luajit smoke.lua PLUGIN_DIR`.
local root = arg[1]
local actions, picks = {}, {}
local out = {
  list = "id1\twhy\\tnot\\nline2\tsel " .. string.rep("é", 100) .. "\tmy tab\tb1\ts1\n",
  sets = "",
}
rex = {
  action = function(a) actions[a.name] = a end,
  exec = function(argv, opts)
    assert(opts.env.LANG == "en_US.UTF-8", "LANG missing")
    return { ok = true, stdout = out[argv[3]] or "", stderr = "" }
  end,
  ui = { pick = function(o)
    table.insert(picks, o)
    if #picks == 1 then return "!sets" end
    if #picks == 3 then return "id1" end
    if #picks == 4 then return "jump" end
    return nil, "cancelled"
  end },
  session = { focus_block = function() return { revision = 1 } end },
  client = { queue = function() end },
}
dofile(root .. "/annotate.lua")
actions.annotate_manage.run({ client_id = "c", session_id = "s2" })
local items = picks[1].items
assert(items[1].title == "why\tnot", items[1].title)
assert(items[1].subtitle == "sel " .. string.rep("é", 76) .. "…", items[1].subtitle)
assert(items[1].detail == "my tab")
assert(picks[1].title == "Annotations (1)")
assert(picks[2].title == "No archived sets", "empty sets must not end the loop")
assert(#picks == 4, "jump must end the manager")
print("ok")
