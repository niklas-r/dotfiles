"""Shared logic for the agent-names plugin: names, state, and Rex calls."""

import contextlib
import fcntl
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAMES_PATH = ROOT / "names.json"
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
CALL_TIMEOUT = 5
# The Rex-bundled CLI, found before PATH: Rex runs action commands with the server's PATH.
REX_APP_BIN = Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS"


class RexError(Exception):
    pass


def log(msg):
    print(f"agent-names: {msg}", file=sys.stderr, flush=True)


# --- names -----------------------------------------------------------------

def load_names(path=NAMES_PATH):
    """Return {agent_name: {"name": Display, "flair": text}} in file order."""
    entries = json.loads(Path(path).read_text())
    return {e["name"].lower(): e for e in entries}


def display_for(name, names):
    """Display name and flair for an agent name, including `jerry-2` forms."""
    base, _, suffix = name.partition("-")
    entry = names.get(name) or names.get(base)
    if entry is None:
        return name, ""
    display = entry["name"] if name in names else f"{entry['name']}-{suffix}"
    return display, entry["flair"]


def is_name(label, names):
    """True for labels this plugin hands out: `jerry`, `jerry-2`, ..."""
    base, dash, suffix = (label or "").partition("-")
    return base in names and (not dash or suffix.isdigit())


def pick_name(names, in_use, rng=random):
    """Random name not in `in_use`; `<name>-2`, `-3`, ... once all are taken."""
    free = [n for n in names if n not in in_use]
    k = 2
    while not free:
        free = [f"{n}-{k}" for n in names if f"{n}-{k}" not in in_use]
        k += 1
    return rng.choice(free)


# --- state -----------------------------------------------------------------

def state_path():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "rex-plugins/agent-names/assignments.json"


@contextlib.contextmanager
def state_lock(path, timeout=None):
    """Exclusive lock around a load-modify-save of the state file.

    whoami and reroll both take it, so neither loses the other's update and
    two agents never pick the same free name. With `timeout`, raises RexError
    once the lock is still held after that many seconds.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / ".assignments.lock", "w") as lock:
        if timeout is None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise RexError(f"state lock still held after {timeout}s")
                    time.sleep(0.05)
        yield


def load_state(path):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}
    except ValueError:
        log(f"ignoring unreadable file {path}")
        return {}


def save_state(path, state):
    """Write atomically: temp file in the same directory, then rename."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def prune(state, live_block_ids):
    return {b: n for b, n in state.items() if b in live_block_ids}


def in_use_names(labels, state, names, exclude_block=None):
    """Names held by live blocks plus names reserved for other blocks."""
    used = {label for label in labels.values() if is_name(label, names)}
    used |= {n for b, n in state.items() if b != exclude_block}
    return used


# --- rex -------------------------------------------------------------------

def rex(*args, timeout=CALL_TIMEOUT, raw=False):
    """Run the rex CLI; parsed JSON stdout, or {} when it prints nothing. With raw, stdout as is."""
    dirs = [os.environ.get("REX_BIN_DIR", ""), str(REX_APP_BIN), os.environ.get("PATH", ""),
            "/opt/homebrew/bin"]
    exe = shutil.which("rex", path=os.pathsep.join(dirs)) or "rex"
    where = f"rex {' '.join(args)}"
    try:
        proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RexError(f"{where}: timed out after {timeout}s")
    except OSError as e:
        raise RexError(f"{where}: {e}")
    if proc.returncode != 0:
        raise RexError(f"{where}: {proc.stderr.strip() or proc.stdout.strip()}")
    if raw:
        return proc.stdout
    try:
        return json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        raise RexError(f"{where}: unexpected output {proc.stdout.strip()!r}")


def block_labels(timeout=CALL_TIMEOUT):
    """{block_id: label} for every block in every session."""
    labels = {}
    for session in rex("ls", "--json", timeout=timeout)["sessions"]:
        reply = rex("block", "ls", "-s", session["session_id"], "--json", timeout=timeout)
        labels.update({b["block_id"]: b.get("label") for b in reply["blocks"]})
    return labels


def give_name(block_id, labels, state, names, timeout=CALL_TIMEOUT):
    """Label the block with its sticky name if free, else a random free one.

    Mutates `state`; the caller saves it. Returns the name given.
    """
    used = in_use_names(labels, state, names, exclude_block=block_id)
    sticky = state.get(block_id)
    name = sticky if sticky and sticky not in used else pick_name(names, used)
    rex("block", "rename", block_id, name, timeout=timeout)
    state[block_id] = name
    return name


def assign(block_id, names, reroll=False, timeout=CALL_TIMEOUT):
    """The block's name, labelling it first if it has none (or always, on reroll).

    Holds the state lock, and drops assignments of blocks that no longer exist.
    """
    path = state_path()
    with state_lock(path, timeout):
        labels = block_labels(timeout)
        if block_id not in labels:
            raise RexError(f"no block {block_id}")
        state = prune(load_state(path), labels)
        label = labels[block_id]
        if reroll:
            state.pop(block_id, None)  # the current label stays in use, so it changes
        if is_name(label, names) and not reroll:
            state[block_id] = name = label
        else:
            name = give_name(block_id, labels, state, names, timeout)
            log(f"named {block_id} {name} (was {label})")
        save_state(path, state)
    return name


def release(block_id, names, timeout=CALL_TIMEOUT):
    """Reset the block's label to Rex's default if it is an agent name; the name it had, or None.

    Keeps the assignment, so an agent restarted in the block gets the name back.
    """
    path = state_path()
    with state_lock(path, timeout):
        label = block_labels(timeout).get(block_id)
        if not (is_name(label, names) or (label and load_state(path).get(block_id) == label)):
            return None
        rex("block", "rename", block_id, "", timeout=timeout)
        log(f"released {block_id} {label}")
    return label


def block_of(name):
    """The block id the state file assigns `name`."""
    block_id = next((b for b, n in load_state(state_path()).items() if n == name), None)
    if block_id is None:
        raise RexError(f"no agent named {name}")
    return block_id


def send(name, message, timeout=CALL_TIMEOUT):
    """Type `message` into the block assigned `name`, then press Enter.

    Targets the block by id with -s and -b both set: Rex resolves a bare -b
    only in the caller's session.
    """
    block_id = block_of(name)
    try:
        rex("send", "-s", block_id, "-b", block_id, "--", message, timeout=timeout)
        rex("send-key", "-s", block_id, "-b", block_id, "enter", timeout=timeout)
    except RexError as e:
        raise RexError(f"cannot reach {name} ({block_id}), its block may be gone: {e}")
