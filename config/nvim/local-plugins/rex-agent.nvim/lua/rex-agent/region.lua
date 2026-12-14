local M = {}

local function normalized_marks()
  local sm = vim.api.nvim_buf_get_mark(0, "<")
  local em = vim.api.nvim_buf_get_mark(0, ">")
  local s_line, s_col, e_line, e_col = sm[1], sm[2], em[1], em[2]
  if s_line > e_line or (s_line == e_line and s_col > e_col) then
    s_line, s_col, e_line, e_col = e_line, e_col, s_line, s_col
  end
  return s_line, s_col, e_line, e_col
end

local function line_text(line)
  return vim.api.nvim_buf_get_lines(0, line - 1, line, false)[1] or ""
end

-- getregionpos gives 1-indexed byte columns, but 0 for a position past the end
-- of the line: on an empty line, or after `$` at the start of a backwards
-- selection. The span uses 0-indexed byte columns, so 0 maps to the line end.
local function regionpos_byte(line, col)
  return col == 0 and #line_text(line) or col - 1
end

-- 0-indexed exclusive byte column just past the character at 0-indexed byte
-- `col`, so a multibyte last character stays whole. At the line end there is
-- no character to step past.
local function end_exclusive(line, col)
  local text = line_text(line)
  return math.min(col + #vim.fn.strpart(text, col, 1, true), #text)
end

local function regionpos_span(mode)
  local opts = { type = mode }
  if mode == "v" and vim.o.selection == "exclusive" then
    local cursor = vim.api.nvim_win_get_cursor(0)
    local start_mark = vim.api.nvim_buf_get_mark(0, "<")
    -- In an exclusive backwards selection, Vim's region helper otherwise drops
    -- the character where the selection started. Include it so the selected
    -- token remains the token the user saw highlighted.
    opts.exclusive = not (cursor[1] == start_mark[1] and cursor[2] == start_mark[2])
  end
  local ok, pos = pcall(vim.fn.getregionpos, vim.fn.getpos("'<"), vim.fn.getpos("'>"), opts)
  if not ok or #pos == 0 then
    return nil
  end
  local first, last = pos[1], pos[#pos]
  local span = { start_line = first[1][2], end_line = last[2][2] }
  if mode == "v" then
    local s_line, e_line = first[1][2], last[2][2]
    span.cols = { regionpos_byte(s_line, first[1][3]), end_exclusive(e_line, regionpos_byte(e_line, last[2][3])) }
  end
  return span
end

local function whole_single_line(span)
  if not span.cols or span.start_line ~= span.end_line then
    return false
  end
  -- An empty span (only the line end selected) also falls back to the line.
  return span.cols[2] <= span.cols[1] or (span.cols[1] == 0 and span.cols[2] >= #line_text(span.start_line))
end

-- Returns the last visual selection as one span value:
-- { start_line = n, end_line = n, cols = { start_col, end_col }? }.
-- Columns are 0-indexed bytes, end exclusive, and are present only for
-- characterwise selections that do not collapse to a whole single line.
function M.visual_region()
  local mode = vim.fn.visualmode()
  local span = vim.fn.exists("*getregionpos") == 1 and regionpos_span(mode) or nil
  if not span then
    local s_line, s_col, e_line, e_col = normalized_marks()
    span = { start_line = s_line, end_line = e_line }
    if mode == "v" then
      local cursor = vim.api.nvim_win_get_cursor(0)
      local start_mark = vim.api.nvim_buf_get_mark(0, "<")
      local include_end = vim.o.selection ~= "exclusive"
        or (cursor[1] == start_mark[1] and cursor[2] == start_mark[2])
        or (s_line == e_line and s_col == e_col)
      span.cols = { s_col, include_end and end_exclusive(e_line, e_col) or e_col }
    end
  end
  if mode ~= "v" or whole_single_line(span) then
    span.cols = nil
  end
  return span
end

function M.visual_range()
  local span = M.visual_region()
  return span.start_line, span.end_line
end

return M
