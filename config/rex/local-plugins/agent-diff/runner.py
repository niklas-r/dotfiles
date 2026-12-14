"""Thin rex/git calls for agent-diff. Logic lives in agent_diff.py."""
import json
import subprocess
from datetime import datetime, timedelta

import agent_diff as ad
import snapshot


class DiffError(Exception):
    pass


def run(cmd, cwd=None, check=True):
    proc = subprocess.run([ad.tool(cmd[0]), *cmd[1:]], cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise DiffError(f"{cmd[0]} {cmd[1]}: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def block_process(block_id):
    """`rex block call process`: {"foreground": {"pid", "name", "cwd"}, ...}."""
    return json.loads(run(["rex", "block", "call", "-b", block_id, "process"]).stdout)


def git(repo, *args):
    return run(["git", "-C", repo, *args], check=False)


def agent_pid(process):
    return (process.get("foreground") or {}).get("pid")


def session_start(process):
    pid = agent_pid(process)
    if not pid:
        raise DiffError("cannot find the agent process")
    elapsed = ad.parse_etime(run(["ps", "-o", "etime=", "-p", str(pid)]).stdout)
    return datetime.now() - timedelta(seconds=elapsed)


def default_branch(repo):
    head = git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head.returncode == 0 and head.stdout.strip():
        return head.stdout.strip()
    for name in ad.BRANCH_FALLBACKS:
        if git(repo, "rev-parse", "--verify", "--quiet", name).returncode == 0:
            return name
    raise DiffError("no default branch found (origin/HEAD, test, main, master)")


def resolve_args(key, block_id, process, repo):
    if git(repo, "rev-parse", "--git-dir").returncode != 0:
        raise DiffError(f"{repo} is not a git repository")
    if key == "1":
        ref = snapshot.ref_name(block_id, agent_pid(process))
        if git(repo, "rev-parse", "--verify", "--quiet", ref).returncode == 0:
            return ad.scope_args(key, ref)
        before = ad.before_arg(session_start(process))
        base = git(repo, "rev-list", "-1", f"--before={before}", "HEAD").stdout.strip()
        if not base:
            raise DiffError(f"no commit before session start ({before})")
        return ad.scope_args(key, base)
    return ad.scope_args(key, default_branch(repo) if key == "2" else None)


def open_diff(key, block_id, session=None):
    """Open a `diff` window running nvim CodeDiff for the agent in `block_id`
    and return its window id. The window closes when nvim exits.
    """
    process = block_process(block_id)
    repo = ad.repo_dir(process)
    if not repo:
        raise DiffError(f"no working directory for {block_id}")
    cmd = ad.codediff_command(resolve_args(key, block_id, process, repo))
    where = ["-s", session] if session else []
    out = run(["rex", "window", "new", *where, "diff", "--json", "-c", repo, "--", "nvim", "-c", cmd])
    return json.loads(out.stdout)["window_id"]
