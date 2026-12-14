"""nvim-pane: one headless nvim per Rex window, shown in a side pane; changed-file list for the picker."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

LABEL = "nvim-pane"
# Rex runs action commands with the server's PATH, which lacks the bundled CLI and Homebrew.
REX_APP_BIN = Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS"
EXTRA_PATH = ("/opt/homebrew/bin", "/usr/local/bin")
SOCKET_WAIT = 3.0
GC_GRACE = 10.0  # a socket this young may belong to a daemon whose window is not listed yet
# A login shell gives the daemon the user's PATH (rg, LSPs), which the Rex server's lacks; $2 adds the rex CLI dir.
DAEMON_SCRIPT = "PATH=\"${2:+$2:}$PATH\"; exec nvim --headless --cmd 'set shortmess+=A' --listen \"$1\""


class PaneError(Exception):
    pass


def tool(name, env=os.environ, extra=EXTRA_PATH):
    """Executable for `name`: the Rex-bundled CLI before PATH, then `extra`."""
    dirs = [env.get("REX_BIN_DIR", ""), str(REX_APP_BIN), env.get("PATH", ""), *extra]
    return shutil.which(name, path=os.pathsep.join(dirs)) or name


def socket_dir(env=os.environ):
    return Path(env.get("XDG_RUNTIME_DIR") or env.get("TMPDIR") or "/tmp") / "rex-nvim-pane"


def socket_path(window_id, env=os.environ):
    return str(socket_dir(env) / (window_id.replace(":", "_") + ".sock"))


def socket_window(path):
    """Inverse of socket_path: the window id a socket file belongs to."""
    return Path(path).stem.replace("_", ":", 1)


def daemon_env(window_id, block_id, session=None, env=os.environ):
    """REX_BLOCK starts as the block that opened the pane, so smart-splits detects Rex at startup;
    ensure_pane then points it at the pane."""
    out = {k: v for k, v in env.items() if k != "REX_SESSION"}
    if session:
        out["REX_SESSION"] = session
    return {**out, "REX_BLOCK": block_id, "REX_NVIM_WINDOW": window_id, "COLORTERM": "truecolor"}


def parse_status(raw):
    """`git status --porcelain=v1 -z` -> sorted [(path, untracked)], deletions skipped."""
    parts = raw.split("\0")
    out, i = [], 0
    while i < len(parts) and parts[i]:
        code, path = parts[i][:2], parts[i][3:]
        i += 2 if "R" in code or "C" in code else 1  # rename/copy entries carry the old path next
        if "D" not in code:
            out.append((path, code == "??"))
    return sorted(out)


def parse_numstat(raw):
    """`git diff --numstat -z --no-renames` -> {path: "+N -M"} ("bin" for binary files)."""
    stats = {}
    for entry in raw.split("\0"):
        fields = entry.split("\t", 2)
        if len(fields) == 3:
            added, deleted, path = fields
            stats[path] = "bin" if added == "-" else f"+{added} -{deleted}"
    return stats


def first_hunk_line(diff):
    """Line of the first hunk's new side from `git diff -U0`, else 1."""
    m = re.search(r"^@@ -\S+ \+(\d+)", diff, re.M)
    return max(int(m.group(1)), 1) if m else 1


def vim_string(s):
    """Double-quoted Vim string literal; ensure_ascii=False keeps non-BMP chars out of surrogate pairs."""
    return json.dumps(s, ensure_ascii=False)


def format_files(root, items):
    """Helper -> Lua protocol: NUL-terminated ROOT, then PATH, STATS, LINE per file."""
    return "".join(f"{field}\0" for field in (root, *(f for i in items for f in (i["id"], i["subtitle"], i["line"]))))


def process_cwd(process):
    return (process.get("foreground") or {}).get("cwd")


def pane_block(blocks, window_id):
    for b in blocks:
        if b.get("window_id") == window_id and b.get("label") == LABEL:
            return b["block_id"]


def run(cmd, cwd=None, env=None, timeout=10):
    try:
        return subprocess.run([tool(cmd[0]), *cmd[1:]], cwd=cwd, env=env, capture_output=True, text=True, errors="surrogateescape", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PaneError(f"{cmd[0]} timed out")


def rex(*args, session=None):
    cmd = ["rex", *args]
    if session:
        cmd[1:1] = ["-s", session]
    proc = run(cmd)
    if proc.returncode != 0:
        raise PaneError(f"rex {args[0]}: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def blocks(session=None):
    return json.loads(rex("block", "ls", "--json", session=session)).get("blocks") or []


def window_of(block_id, session=None):
    for b in blocks(session):
        if b.get("block_id") == block_id:
            return b["window_id"]
    raise PaneError(f"no block {block_id}")


def alive(sock):
    return run(["nvim", "--server", sock, "--remote-expr", "1"]).returncode == 0


def nvim_expr(sock, expr):
    proc = run(["nvim", "--server", sock, "--remote-expr", expr])
    if proc.returncode != 0:
        raise PaneError(f"nvim: {proc.stderr.strip()}")
    return proc.stdout.strip()


def live_windows():
    ids = set()
    for s in json.loads(rex("ls", "--json")).get("sessions") or []:
        wins = json.loads(rex("window", "ls", "--json", "-s", s["session_id"])).get("windows") or []
        ids.update(w["window_id"] for w in wins)
    return ids


def gc():
    """Quit daemons whose window is gone."""
    d = socket_dir()
    if not d.is_dir():
        return
    live = live_windows()
    if not live:
        return
    for sock in d.glob("*.sock"):
        if socket_window(sock) not in live and time.time() - sock.stat().st_mtime > GC_GRACE:
            run(["nvim", "--server", str(sock), "--remote-send", r"<C-\><C-N>:qa!<CR>"])
            sock.unlink(missing_ok=True)


def ensure_daemon(window_id, root, block_id, session=None):
    sock = socket_path(window_id)
    Path(sock).parent.mkdir(parents=True, exist_ok=True)
    if Path(sock).exists():
        if alive(sock):
            return sock
        Path(sock).unlink()
    subprocess.Popen(
        [os.environ.get("SHELL", "/bin/zsh"), "-l", "-c", DAEMON_SCRIPT, "nvim-pane", sock, os.path.dirname(tool("rex"))], cwd=root, env=daemon_env(window_id, block_id, session),
        start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + SOCKET_WAIT
    while time.monotonic() < deadline:
        if Path(sock).exists() and alive(sock):
            return sock
        time.sleep(0.1)
    raise PaneError("nvim daemon did not start")


def git(root, *args):
    return run(["git", "-C", root, "--literal-pathspecs", "-c", "core.quotepath=off", *args])


def find_root(block_id, session=None):
    window = window_of(block_id, session)
    pane = pane_block(blocks(session), window)
    sock = socket_path(window)
    if pane == block_id and Path(sock).exists() and alive(sock):
        cwd = nvim_expr(sock, "getcwd()")
    else:
        cwd = process_cwd(json.loads(rex("block", "call", "-b", block_id, "process")))
    if not cwd:
        raise PaneError(f"no working directory for {block_id}")
    top = git(cwd, "rev-parse", "--show-toplevel")
    return top.stdout.strip() if top.returncode == 0 and top.stdout.strip() else cwd


def changed_files(root):
    entries = parse_status(git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout)
    stats = parse_numstat(git(root, "diff", "HEAD", "--numstat", "-z", "--no-renames").stdout)
    items = []
    for path, untracked in entries:
        line = 1 if untracked else first_hunk_line(git(root, "diff", "HEAD", "-U0", "--no-renames", "--", path).stdout)
        items.append({"id": path, "title": path, "subtitle": "new" if untracked else stats.get(path, ""), "line": line})
    return items


def ensure_pane(block_id, root, session=None):
    """Daemon and pane for the block's window; returns (socket, pane block id, created)."""
    gc()
    window = window_of(block_id, session)
    sock = ensure_daemon(window, root, block_id, session)
    pane, created = pane_block(blocks(session), window), False
    if not pane:
        out = rex("split", "-b", block_id, "--split=right", "--ratio", "50", "--label", LABEL, "-c", root, "--json",
                  "--", "nvim", "--server", sock, "--remote-ui")
        pane, created = json.loads(out)["block_ids"][0], True
    nvim_expr(sock, f"setenv('REX_BLOCK', {vim_string(pane)})")
    return sock, pane, created


def toggle(block_id, session=None):
    gc()
    window = window_of(block_id, session)
    all_blocks = blocks(session)
    pane = pane_block(all_blocks, window)
    if pane:
        if sum(b.get("window_id") == window for b in all_blocks) > 1:
            rex("block", "close", pane)
        return
    ensure_pane(block_id, find_root(block_id, session), session)


def open_file(block_id, root, path, line, session=None):
    sock, pane, _ = ensure_pane(block_id, root, session)
    abs_path = os.path.join(root, path)
    nvim_expr(sock, f"execute('drop ' .. fnameescape({vim_string(abs_path)})) .. execute('call cursor({int(line)}, 1)')")
    rex("focus", pane)
