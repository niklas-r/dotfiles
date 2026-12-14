"""Pure logic for agent-diff: scope -> CodeDiff args, timestamps, paths."""
import os
import shutil
from pathlib import Path

SCOPES = {
    "1": "Changes from this session",
    "2": "Changes vs base",
    "3": "Uncommitted changes",
}
BRANCH_FALLBACKS = ("test", "main", "master")
# Rex runs action commands with the server's PATH, which lacks the bundled CLI and Homebrew.
REX_APP_BIN = Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS"
EXTRA_PATH = ("/opt/homebrew/bin", "/usr/local/bin")


def tool(name, env=os.environ, extra=EXTRA_PATH):
    """Executable for `name`: the Rex-bundled CLI before PATH, then `extra`."""
    dirs = [env.get("REX_BIN_DIR", ""), str(REX_APP_BIN), env.get("PATH", ""), *extra]
    return shutil.which(name, path=os.pathsep.join(dirs)) or name


def scope_args(key, base):
    """CodeDiff revision args. `base` is a commit (key 1) or a branch (key 2)."""
    if key == "1":
        return [base]
    if key == "2":
        return [base + "..."]
    return ["HEAD"]


def parse_etime(text):
    """`ps -o etime=` output ([[dd-]hh:]mm:ss) -> elapsed seconds."""
    days, _, clock = text.strip().rpartition("-")
    secs = 0
    for part in clock.split(":"):
        secs = secs * 60 + int(part)
    return secs + int(days or 0) * 86400


def before_arg(ts):
    return ts.isoformat(sep=" ")


def repo_dir(process):
    """cwd of the block's foreground process (the agent), from `rex block call process`."""
    return (process.get("foreground") or {}).get("cwd")


def codediff_command(args):
    """CodeDiff finds the repo from nvim's cwd; a --repo path would go through vim.fn.expand."""
    return " ".join(["CodeDiff", "--exit-on-close", *args])
