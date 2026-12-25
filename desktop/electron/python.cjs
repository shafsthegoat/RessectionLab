'use strict';
// The repository's Python and its import path on this platform. Run directly, it starts that Python with the given arguments.
const path = require('node:path');
const repo = path.resolve(__dirname, '../..'), windows = process.platform === 'win32';
const python = path.join(repo, '.venv', windows ? 'Scripts/python.exe' : 'bin/python');
// packaging/windows stands in for the POSIX modules the engine imports.
const sourcePath = [path.join(repo, 'src'), ...(windows ? [path.join(repo, 'packaging/windows')] : [])].join(path.delimiter);
module.exports = { python, sourcePath };
if (require.main === module) {
  const { status, error } = require('node:child_process').spawnSync(python, process.argv.slice(2),
    { stdio: 'inherit', env: { ...process.env, PYTHONPATH: sourcePath, PYTHONUTF8: '1' } });
  if (error) throw error;
  process.exitCode = status ?? 1;
}
