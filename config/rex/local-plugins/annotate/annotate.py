"""Annotation store and Markdown export for the Rex annotate plugin (stdlib only)."""
import json
import os
import re
import uuid
from datetime import datetime, timezone


class AnnotateError(Exception):
    pass


def state_dir(env=os.environ):
    base = env.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "rex-annotate")


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


def write_lines(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    os.replace(tmp, path)


def active_path(env=os.environ):
    return os.path.join(state_dir(env), "annotations.jsonl")


def archives_path(env=os.environ):
    return os.path.join(state_dir(env), "archives.jsonl")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize(text):
    return _CONTROL.sub("", text.replace("\t", "    ").replace("\r\n", "\n").replace("\r", ""))


def find(rows, row_id, what="annotation"):
    for row in rows:
        if row["id"] == row_id:
            return row
    raise AnnotateError(f"no such {what}: {row_id}")


def add(selected_text, comment, session_id="", session="", block_id="", title="", cwd="", env=os.environ):
    selected_text = sanitize(selected_text)
    comment = sanitize(comment).strip()
    if not comment:
        raise AnnotateError("empty comment")
    ann = {
        "id": uuid.uuid4().hex[:12], "selected_text": selected_text, "comment": comment,
        "created_at": now(), "session_id": session_id, "session": session,
        "block_id": block_id, "title": title, "cwd": cwd,
    }
    write_lines(active_path(env), read_lines(active_path(env)) + [ann])
    return ann["id"]


def edit(ann_id, comment, env=os.environ):
    rows = read_lines(active_path(env))
    comment = sanitize(comment).strip()
    if not comment:
        raise AnnotateError("empty comment")
    find(rows, ann_id)["comment"] = comment
    write_lines(active_path(env), rows)


MARKER = "<!-- Write your comment below this line. Everything above it is ignored. -->"
QUOTE_LINES = 30
META_KEYS = ("session_id", "session", "block_id", "title", "cwd")


def drafts_dir(env=os.environ):
    return os.path.join(state_dir(env), "drafts")


def format_draft(selected_text, comment=""):
    lines = selected_text.strip("\r\n").split("\n") if selected_text.strip() else []
    quote = [f"> {line}" for line in lines[:QUOTE_LINES]]
    if len(lines) > QUOTE_LINES:
        quote.append(f"> … ({len(lines) - QUOTE_LINES} more lines)")
    return "\n".join(quote or ["> (nothing selected: general comment)"]) + f"\n\n{MARKER}\n\n{comment}"


def parse_draft(text):
    lines = text.replace("\r\n", "\n").split("\n")
    if MARKER not in lines:
        raise AnnotateError("marker line missing from draft")
    return "\n".join(lines[lines.index(MARKER) + 1:]).strip()


def write_draft(selected_text, comment, meta, env=os.environ):
    """Draft text plus a JSON sidecar telling `finish_draft` what to do with it; returns the draft path."""
    path = os.path.join(drafts_dir(env), uuid.uuid4().hex[:12] + ".md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(format_draft(selected_text, comment))
    with open(path + ".json", "w", encoding="utf-8") as f:
        json.dump({**meta, "selected_text": selected_text}, f, ensure_ascii=False)
    return path


def draft_for_new(selected_text, meta, env=os.environ):
    return write_draft(sanitize(selected_text), "", dict(zip(META_KEYS, meta)), env)


def draft_for_existing(ann_id, env=os.environ):
    ann = find(read_lines(active_path(env)), ann_id)
    return write_draft(ann["selected_text"], ann["comment"], {"id": ann_id}, env)


def finish_draft(path, env=os.environ):
    """Store the edited draft as a new annotation or an update. False when the comment is empty."""
    with open(path, encoding="utf-8") as f:
        comment = parse_draft(f.read())
    if not comment:
        return False
    with open(path + ".json", encoding="utf-8") as f:
        meta = json.load(f)
    if "id" in meta:
        edit(meta["id"], comment, env)
    else:
        add(meta["selected_text"], comment, *(meta.get(k, "") for k in META_KEYS), env=env)
    return True


def remove_draft(path):
    for p in (path, path + ".json"):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass


def delete(ann_id, env=os.environ):
    rows = read_lines(active_path(env))
    find(rows, ann_id)
    write_lines(active_path(env), [r for r in rows if r["id"] != ann_id])


def archive(env=os.environ):
    rows = read_lines(active_path(env))
    if not rows:
        raise AnnotateError("no annotations")
    set_id = uuid.uuid4().hex[:12]
    write_lines(archives_path(env), read_lines(archives_path(env)) + [{"id": set_id, "archived_at": now(), "annotations": rows}])
    write_lines(active_path(env), [])
    return set_id


def restore(set_id, env=os.environ):
    sets = read_lines(archives_path(env))
    found = find(sets, set_id, "archived set")
    write_lines(active_path(env), read_lines(active_path(env)) + found["annotations"])
    write_lines(archives_path(env), [s for s in sets if s["id"] != set_id])


def delete_archive(set_id, env=os.environ):
    sets = read_lines(archives_path(env))
    find(sets, set_id, "archived set")
    write_lines(archives_path(env), [s for s in sets if s["id"] != set_id])


def fence_for(text):
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    return "`" * max(longest + 1, 3)


def format_markdown(annotations):
    sections = []
    for i, ann in enumerate(annotations, 1):
        source = " / ".join(p for p in (ann.get("session"), ann.get("title")) if p)
        location = f" ({source})" if source else ""
        selection = ann["selected_text"].strip("\r\n")
        if not selection.strip():
            quoted = None
        elif "\n" in selection:
            fence = fence_for(selection)
            quoted = f"Comment on:\n{fence}\n{selection}\n{fence}"
        else:
            quoted = f'Comment on: "{selection.strip()}"'
        comment = ann["comment"].strip().replace("\r\n", "\n").replace("\n", "\n> ")
        body = f"{quoted}\n> {comment}" if quoted else f"> {comment}"
        sections.append(f"## Annotation {i}{location}\n{body}")
    return "# Annotations on terminal selections\n\n" + "\n\n".join(sections) + "\n"


_ESCAPES = {"\\": "\\\\", "\t": "\\t", "\n": "\\n"}


def escape(text):
    return "".join(_ESCAPES.get(c, c) for c in text)


def format_list(annotations):
    """One line per annotation: id, comment, selection, title, block id, session id; fields escaped."""
    return "".join(
        "\t".join(escape(f) for f in (a["id"], a["comment"], a["selected_text"], a.get("title", ""), a.get("block_id", ""), a.get("session_id", ""))) + "\n"
        for a in annotations
    )


def format_archives(sets):
    return "".join(f"{s['id']}\t{s['archived_at']}\t{len(s['annotations'])}\n" for s in sets)
