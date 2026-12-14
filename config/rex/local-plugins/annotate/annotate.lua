-- annotate for Rex: annotate terminal selections, then copy them as Markdown or hand them to the
-- agent in the focused pane. `annotate_capture` comments on the selection, `annotate_manage` lists,
-- edits, jumps to, copies and archives annotations.
local dir = debug.getinfo(1, "S").source:match("^@?(.*)/[^/]*$")
local terminal = "com.superlogical.terminal"

local UTF8 = { LANG = "en_US.UTF-8" }

local function run(argv, opts)
  opts = opts or {}
  opts.env = UTF8
  local r, err = rex.exec(argv, opts)
  if r == nil then error(err, 0) end
  if not r.ok then error(r.stderr, 0) end
  return r.stdout
end

local function helper(args, stdin)
  local argv = { "python3", dir .. "/bin/annotate" }
  for _, a in ipairs(args) do table.insert(argv, a) end
  return run(argv, { stdin = stdin })
end

local function unescape(s)
  return (s:gsub("\\(.)", { t = "\t", n = "\n", ["\\"] = "\\" }))
end

local function list()
  local rows = {}
  for line in helper({ "list" }):gmatch("[^\n]+") do
    local f = {}
    for field in (line .. "\t"):gmatch("([^\t]*)\t") do table.insert(f, unescape(field)) end
    table.insert(rows, { id = f[1], comment = f[2], selection = f[3], title = f[4], block_id = f[5], session_id = f[6] })
  end
  return rows
end

local function preview(text, max)
  local line = text:match("[^\n]*%S[^\n]*") or ""
  line = line:match("^%s*(.-)%s*$")
  local n = 0
  for pos in line:gmatch("()[\1-\127\194-\244][\128-\191]*") do
    n = n + 1
    if n > max then return line:sub(1, pos - 1) .. "…" end
  end
  return line
end

local function pick(opts)
  local id, why = rex.ui.pick(opts)
  if id == nil and why ~= "cancelled" then error("annotate: prompt failed (" .. tostring(why) .. ")", 0) end
  return id
end

-- Floating nvim on a draft file; `bin/annotate edit` stores the comment and the layer closes when it exits.
local function open_editor(draft)
  local r, err = rex.session.new_layer{
    bounds = { 0.15, 0.15, 0.7, 0.6 }, focus = true,
    layout = rex.layout.block{
      flavor = "com.superlogical.terminal.shell",
      options = { command = { "python3", dir .. "/bin/annotate", "edit", draft } },
    },
  }
  if r == nil then
    helper({ "discard", draft })
    error("annotate: editor failed: " .. tostring(err), 0)
  end
end

local function session_label(session_id)
  local r = rex.call("session.list")
  for _, s in ipairs(r and r.sessions or {}) do
    if s.session_id == session_id then return s.label end
  end
  return ""
end

local function foreground_cwd(block_id)
  local ok, p = pcall(rex.block.call, terminal, "process", { block_id = block_id })
  return ok and p and p.foreground and p.foreground.cwd or ""
end

local function copy(md)
  run({ "pbcopy" }, { stdin = md })
end

-- Text to comment on and where it came from: the live selection (pane.copy into an emptied
-- clipboard, polled in case the copy is async), else the clipboard, else none. The previous text
-- clipboard is always restored.
local function selection(ctx, text)
  if text then return text end
  local saved = run({ "pbpaste" })
  local ok, result = pcall(function()
    copy("")
    local r, err = rex.call("client.perform", {
      client_id = ctx.client_id, action = "pane.copy", session_id = ctx.session_id,
      block_id = ctx.block_id, timeout_ms = 3000,
    })
    if r == nil then return "" end
    for _ = 1, 5 do
      local got = run({ "pbpaste" })
      if got ~= "" then return got end
      run({ "sleep", "0.05" })
    end
    return ""
  end)
  copy(saved)
  if not ok then error(result, 0) end
  if result:find("%S") then return result end
  if saved:find("%S") then return saved end
  return ""
end

local function archive_after(archive)
  if archive then helper({ "archive" }) end
end

-- The root record's state outlives the agent, so its owner must still be the foreground process.
local function idle_agent(block_id)
  local ok, status = pcall(rex.block.call, terminal, "program_status", { block_id = block_id })
  local root
  for _, rec in ipairs(ok and status and status.records or {}) do
    if rec.id == nil then root = rec end
  end
  if not root or (root.state ~= "idle" and root.state ~= "done") then
    return false, "state: " .. (root and root.state or "none")
  end
  local pok, proc = pcall(rex.block.call, terminal, "process", { block_id = block_id })
  local fg = pok and proc and proc.foreground
  if not (root.owner and fg and root.owner.pid == fg.pid and root.owner.name == fg.name) then
    return false, "agent has exited"
  end
  return true
end

local function deliver(ctx, enter)
  local ready, why = idle_agent(ctx.block_id)
  if not ready then error("annotate: no idle agent in this pane (" .. why .. ")", 0) end
  local function write(data)
    local r, err = rex.block.call(terminal, "write", { block_id = ctx.block_id, data = data })
    if r == nil then error("annotate: write failed: " .. tostring(err), 0) end
  end
  local text = helper({ "md" })
  local modes = rex.block.call(terminal, "modes", { block_id = ctx.block_id })
  local bracketed = false
  for _, m in ipairs(modes and modes.modes or {}) do
    if m.name == "bracketed_paste" and m.set then bracketed = true end
  end
  if bracketed then
    local n
    repeat text, n = text:gsub("\27%[201~", "") until n == 0
    write("\27[200~" .. text .. "\27[201~")
  else
    write((text:gsub("\n", "\r")))
  end
  if enter then
    run({ "sleep", "0.15" })
    write("\r")
  end
  helper({ "archive" })
end

rex.action{
  name = "annotate_capture",
  title = "Annotate: Comment on selection…",
  description = "Comment on the selected terminal text and save it.",
  args = { text = "string?" },
  run = function(ctx, args)
    local text = selection(ctx, args.text)
    local tok, t = pcall(rex.block.call, terminal, "title", { block_id = ctx.block_id })
    local title = tok and t and t.title or ""
    open_editor(helper({ "draft", "new", ctx.session_id or "", session_label(ctx.session_id), ctx.block_id or "", title,
      foreground_cwd(ctx.block_id) }, text):match("[^\n]+"))
  end,
}

rex.action{
  name = "annotate_copy",
  title = "Annotate: Copy as Markdown",
  description = "Copy all annotations as Markdown, optionally archiving them.",
  args = { archive = "boolean?" },
  run = function(_, args)
    copy(helper({ "md" }))
    archive_after(args.archive)
  end,
}

rex.action{
  name = "annotate_paste",
  title = "Annotate: Paste into agent",
  description = "Paste all annotations into the focused agent's prompt, then archive them.",
  run = function(ctx) deliver(ctx, false) end,
}

rex.action{
  name = "annotate_send",
  title = "Annotate: Send to agent",
  description = "Paste all annotations into the focused agent's prompt and submit, then archive them.",
  run = function(ctx) deliver(ctx, true) end,
}

local function annotation_menu(ctx, row)
  local choice = pick{ title = preview(row.comment, 60), items = {
    { id = "jump", title = "Jump to pane", icon = "terminal" },
    { id = "edit", title = "Edit comment", icon = "document" },
    { id = "copy", title = "Copy this one", icon = "link" },
    { id = "delete", title = "Delete", icon = "tag" },
  } }
  if choice == "jump" then
    local ok, r = pcall(rex.session.focus_block, { block_id = row.block_id, session_id = row.session_id })
    if not ok or r == nil then error("annotate: pane is gone", 0) end
    if ctx.client_id and row.session_id ~= ctx.session_id then
      rex.client.queue("session.select", { session_id = row.session_id })
    end
    return "stop"
  elseif choice == "edit" then
    open_editor(helper({ "draft", "edit", row.id }):match("[^\n]+"))
    return "stop"
  elseif choice == "copy" then
    copy(helper({ "md", row.id }))
  elseif choice == "delete" then
    helper({ "delete", row.id })
  end
end

local function set_menu(set_id)
  local choice = pick{ title = "Archived set", items = {
    { id = "restore", title = "Restore" },
    { id = "copy", title = "Copy" },
    { id = "delete", title = "Delete" },
  } }
  if choice == "restore" then
    helper({ "restore", set_id })
  elseif choice == "copy" then
    copy(helper({ "md-set", set_id }))
  elseif choice == "delete" then
    helper({ "delete-set", set_id })
  end
end

local function sets_menu()
  local items = {}
  for line in helper({ "sets" }):gmatch("[^\n]+") do
    local id, at, count = line:match("^([^\t]+)\t([^\t]+)\t(%d+)$")
    table.insert(items, { id = id, title = at, detail = count .. " annotations" })
  end
  if #items == 0 then
    pick{ title = "No archived sets", items = { { id = "back", title = "Back" } } }
    return
  end
  local id = pick{ title = "Archived sets", items = items }
  if id then set_menu(id) end
end

rex.action{
  name = "annotate_manage",
  title = "Annotate: Manage…",
  description = "List, edit, jump to, copy, archive and restore annotations.",
  run = function(ctx)
    while true do
      local items, by_id = {}, {}
      for _, row in ipairs(list()) do
        by_id[row.id] = row
        table.insert(items, { id = row.id, title = preview(row.comment, 80), subtitle = preview(row.selection, 80), detail = row.title })
      end
      table.insert(items, { id = "!copy", title = "Copy all", icon = "link" })
      table.insert(items, { id = "!copy_archive", title = "Copy all and archive", icon = "link" })
      table.insert(items, { id = "!sets", title = "Archived sets…", icon = "folder" })
      local id = pick{ title = "Annotations (" .. #items - 3 .. ")", items = items }
      if id == nil then return end
      if id == "!copy" or id == "!copy_archive" then
        copy(helper({ "md" }))
        archive_after(id == "!copy_archive")
      elseif id == "!sets" then
        sets_menu()
      elseif annotation_menu(ctx, by_id[id]) == "stop" then
        return
      end
    end
  end,
}
