-- Talks to Rex through the `rex` CLI: finds agent blocks and writes to them.
local agents = require("rex-agent.agents")

local M = {}

local TIMEOUT_MS = 3000
local SUBMIT_DELAY_MS = 150
local JSON_OPTS = { luanil = { object = true, array = true } }

local function start(job, args, stdin, cb)
  local cmd = vim.list_extend({ "rex" }, args)
  local name = "`" .. table.concat(cmd, " ") .. "`"
  job.open[name] = true
  job.pending = job.pending + 1
  local function finish(json, err)
    job.open[name] = nil
    job.pending = job.pending - 1
    pcall(cb, json, err)
  end
  local ok, handle = pcall(vim.system, cmd, { text = true, stdin = stdin }, function(r)
    if r.code ~= 0 then
      return finish(nil, vim.trim(r.stderr or "") ~= "" and vim.trim(r.stderr) or (name .. " exited " .. r.code))
    end
    local decoded, json = pcall(vim.json.decode, r.stdout, JSON_OPTS)
    if not decoded then return finish(nil, "invalid output from " .. name) end
    finish(json or {})
  end)
  if ok then table.insert(job.handles, handle) else finish(nil, "rex not available") end
end

-- Runs rex commands concurrently; `wait` blocks once for all of them (chained ones included).
local function new_job()
  local job = { pending = 0, open = {}, handles = {} }
  job.run = function(args, stdin, cb) start(job, args, stdin, cb) end
  job.wait = function()
    if vim.wait(TIMEOUT_MS, function() return job.pending == 0 end, 5) then return nil end
    for _, h in ipairs(job.handles) do pcall(h.kill, h, 9) end
    return "timed out after " .. TIMEOUT_MS / 1000 .. "s waiting for " .. next(job.open)
  end
  return job
end

local function rex(args, stdin)
  local job, out, err = new_job(), nil, nil
  job.run(args, stdin, function(json, e) out, err = json, e end)
  local werr = job.wait()
  if werr then return nil, werr end
  return out, err
end

local function call_args(id, method, payload)
  local args = { "block", "call", "-b", id, method }
  if payload then table.insert(args, "-") end
  return args
end

local function call(id, method, payload)
  return rex(call_args(id, method, payload), payload and vim.json.encode(payload))
end

local function root_record(status)
  for _, rec in ipairs(status.records or {}) do
    if not rec.id then return rec end
  end
end

-- Agents in this session (every non-own block reporting a root program_status), or nil and an error.
function M.agents()
  local own = vim.env.REX_BLOCK
  local ls, err = rex({ "block", "ls", "--json" })
  if not ls then return nil, err end
  local blocks, own_window, list = ls.blocks or {}, vim.env.REX_NVIM_WINDOW, {}
  for _, b in ipairs(blocks) do
    if own_window == nil and b.block_id == own then own_window = b.window_id end
  end
  local job, closed = new_job(), false
  for _, b in ipairs(blocks) do
    local id = b.block_id
    if id and id ~= own then
      job.run(call_args(id, "program_status"), nil, function(status)
        local root = not closed and status and root_record(status)
        if not root then return end
        local agent = {
          id = id,
          app = root.app or root.effective_app or "agent",
          label = b.label or id,
          state = root.state or "idle",
          cwd = "",
          same_tab = own_window ~= nil and b.window_id == own_window,
        }
        table.insert(list, agent)
        if closed then return end
        job.run(call_args(id, "process"), nil, function(proc)
          agent.cwd = proc and proc.foreground and proc.foreground.cwd or ""
        end)
      end)
    end
  end
  job.wait()
  closed = true
  table.sort(list, function(x, y) return x.label < y.label end)
  return list
end

local function write(id, data)
  local _, err = call(id, "write", { data = data })
  return err == nil, err
end

-- Pastes `text` at the agent's cursor; with `submit`, then presses Enter. true, or false and an error.
function M.send(id, text, submit)
  local modes, err = call(id, "modes")
  if not modes then return false, err end
  local bracketed = false
  for _, m in ipairs(modes.modes or {}) do
    if m.name == "bracketed_paste" and m.set then bracketed = true end
  end
  local ok, werr = write(id, agents.encode_paste(text, bracketed))
  if not ok or not submit then return ok, werr end
  vim.wait(SUBMIT_DELAY_MS)
  return write(id, "\r")
end

return M
