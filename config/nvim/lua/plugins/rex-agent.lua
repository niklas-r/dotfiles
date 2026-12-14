return {
  dir = vim.fn.stdpath 'config' .. '/local-plugins/rex-agent.nvim',
  name = 'rex-agent.nvim',
  cond = vim.env.REX_BLOCK ~= nil or vim.env.REX_NVIM_WINDOW ~= nil,
  cmd = 'RexAgent',
  keys = {
    { '<leader>ac', function() require('rex-agent').comment_line() end, desc = 'rex-agent: comment line' },
    { '<leader>ac', function() require('rex-agent').comment_selection() end, mode = 'x', desc = 'rex-agent: comment selection' },
    { '<leader>al', function() require('rex-agent').list_comments() end, desc = 'rex-agent: list comments' },
    { '<leader>as', function() require('rex-agent').send_all { submit = false } end, desc = 'rex-agent: paste comments to agent' },
    { '<leader>aS', function() require('rex-agent').send_all { submit = true } end, desc = 'rex-agent: send comments to agent' },
    { '<leader>ai', function() require('rex-agent').ref_line() end, desc = 'rex-agent: reference line at agent cursor' },
    { '<leader>ai', function() require('rex-agent').ref_selection() end, mode = 'x', desc = 'rex-agent: reference selection at agent cursor' },
  },
  opts = {
    clear_after_send = true,
  },
}
