"""Agent lookup, waiting and spawning for bin/agent, on top of agent_names."""

import contextlib
import os
import shlex
import time
import urllib.parse

import agent_names as an
from agent_names import CALL_TIMEOUT, RexError

SPAWN_TIMEOUT = 15
# Runs "$@" (the command, as positional args), then stays in a login shell once it exits.
SHELL_AFTER = '"$@"; exec "$0" -l -i'


class NameUnavailable(Exception):
    pass


def run(name, command, timeout=CALL_TIMEOUT):
    """Type the shell-quoted `command` into the block assigned `name`, then press Enter."""
    an.send(name, shlex.join(command), timeout)


def block_call(block_id, method, timeout=CALL_TIMEOUT):
    return an.rex("block", "call", "-s", block_id, "-b", block_id, method, timeout=timeout)


def name_taken(name, labels, state):
    """The live block holding `name` as its label or its assignment (a released block), else None."""
    return (next((b for b, label in labels.items() if label == name), None)
            or next((b for b, n in state.items() if n == name and b in labels), None))


def agent_info(block_id, name, released=False, timeout=CALL_TIMEOUT):
    """{name, block_id, cwd, program, app, state, released}; a failing block call leaves its fields null."""
    agent = {"name": name, "block_id": block_id, "cwd": None, "program": None, "app": None, "state": None,
             "released": released}
    with contextlib.suppress(RexError):
        fg = block_call(block_id, "process", timeout).get("foreground") or {}
        agent["cwd"], agent["program"] = fg.get("cwd"), fg.get("name")
    if not agent["cwd"]:
        with contextlib.suppress(RexError):
            pwd = block_call(block_id, "pwd", timeout).get("pwd")
            agent["cwd"] = urllib.parse.unquote(urllib.parse.urlparse(pwd).path) if pwd else None
    with contextlib.suppress(RexError):
        records = block_call(block_id, "program_status", timeout).get("records") or []
        if records:
            root = next((r for r in records if "id" not in r), records[0])  # records with an id are subagents
            agent["app"], agent["state"] = root.get("app"), root.get("state")
    return agent


def agents(names, timeout=CALL_TIMEOUT):
    """Every live named block: its label when that is an agent name or its assignment, else its
    assignment (a block released on agent exit, `released` true)."""
    labels = an.block_labels(timeout)
    state = an.prune(an.load_state(an.state_path()), labels)
    named = []
    for b, label in labels.items():
        if an.is_name(label, names) or (label and state.get(b) == label):
            named.append((label, b, False))
        elif b in state:
            named.append((state[b], b, True))
    return [agent_info(b, name, released, timeout) for name, b, released in sorted(named)]


def get(name, names, any_label=False, timeout=CALL_TIMEOUT):
    """The live agent named `name`; with any_label, any live block whose label or assignment is `name`."""
    if any_label:
        labels = an.block_labels(timeout)
        block_id = name_taken(name, labels, an.load_state(an.state_path()))
        if block_id is None:
            raise RexError(f"no live block holds the name {name}")
        return agent_info(block_id, name, labels[block_id] != name, timeout)
    agent = next((a for a in agents(names, timeout) if a["name"] == name), None)
    if agent is None:
        raise RexError(f"no live agent named {name}")
    return agent


def wait(name, states, names, timeout, poll=1.0):
    """Poll until the agent's state is one of `states`; the agent, or RexError on timeout or when gone."""
    deadline = time.monotonic() + timeout
    while True:
        agent = get(name, names)
        if agent["state"] in states:
            return agent
        if time.monotonic() >= deadline:
            raise RexError(f"{name} is still {agent['state']} after {timeout}s")
        time.sleep(poll)


def read(name, lines, timeout=CALL_TIMEOUT):
    """The last `lines` lines of the agent's screen and scrollback, soft wraps joined."""
    block_id = an.block_of(name)
    text = an.rex("capture", "-s", block_id, "-b", block_id, "--trim", "--unwrap", timeout=timeout, raw=True)
    return "\n".join(text.splitlines()[-lines:])


def shell_wrapped(command):
    """argv that runs `command` in an interactive login $SHELL, then leaves that shell in the block."""
    shell = os.environ.get("SHELL") or "/bin/zsh"
    return [shell, "-l", "-i", "-c", SHELL_AFTER, shell, *command]


def spawn(name, cwd, command, session=None, focus=False, timeout=CALL_TIMEOUT):
    """Run `command` in a new window labelled `name` and record the name for its block.

    The block keeps a login shell once the command exits, so it can be restarted in place.
    Holds the state lock, so whoami in the new block waits and then keeps the name.
    """
    if not an.NAME_RE.match(name):
        raise NameUnavailable(f"invalid name {name!r} (must match {an.NAME_RE.pattern})")
    path = an.state_path()
    with an.state_lock(path, timeout):
        labels = an.block_labels(timeout)
        state = an.prune(an.load_state(path), labels)
        if name_taken(name, labels, state):
            raise NameUnavailable(f"name {name} is already used by a live block")
        args = ["run", "--cwd", cwd, "--label", name, f"--focus={str(focus).lower()}", "--json", "--shell=none"]
        args += ["-s", session] if session else []
        reply = an.rex(*args, "--", *shell_wrapped(command), timeout=max(timeout, SPAWN_TIMEOUT))
        try:
            block_id = reply["block_ids"][0]
        except (KeyError, IndexError, TypeError):
            raise RexError(f"rex run: no block id in {reply!r}")
        state[block_id] = name
        an.save_state(path, state)
    return block_id
