import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import annotate as an


class Store(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {"XDG_STATE_HOME": tmp.name}

    def add(self, sel="x", comment="c"):
        return an.add(sel, comment, "s:1", "work", "b:1", "tab", "/cwd", self.env)

    def test_round_trip_oldest_first(self):
        a, b = self.add("one"), self.add("two")
        rows = an.read_lines(an.active_path(self.env))
        self.assertEqual([r["id"] for r in rows], [a, b])
        self.assertEqual(rows[0]["session"], "work")
        self.assertEqual(rows[0]["cwd"], "/cwd")

    def test_comment_is_trimmed_and_backslash_n_kept(self):
        self.add(comment=" a\\nb \n")
        self.assertEqual(an.read_lines(an.active_path(self.env))[0]["comment"], "a\\nb")

    def test_comment_control_chars_stripped_newline_kept(self):
        self.add(comment="a\x1b[2J\nb\x00")
        self.assertEqual(an.read_lines(an.active_path(self.env))[0]["comment"], "a[2J\nb")

    def test_empty_comment_rejected(self):
        with self.assertRaises(an.AnnotateError):
            self.add(comment="  ")

    def test_edit_and_delete(self):
        a, b = self.add(), self.add()
        an.edit(a, "new", self.env)
        an.delete(b, self.env)
        self.assertEqual([(r["id"], r["comment"]) for r in an.read_lines(an.active_path(self.env))], [(a, "new")])
        with self.assertRaises(an.AnnotateError):
            an.delete(b, self.env)

    def test_archive_and_restore(self):
        a = self.add()
        set_id = an.archive(self.env)
        self.assertEqual(an.read_lines(an.active_path(self.env)), [])
        b = self.add()
        an.restore(set_id, self.env)
        self.assertEqual([r["id"] for r in an.read_lines(an.active_path(self.env))], [b, a])
        self.assertEqual(an.read_lines(an.archives_path(self.env)), [])

    def test_archive_empty_fails_and_delete_set(self):
        with self.assertRaises(an.AnnotateError):
            an.archive(self.env)
        self.add()
        set_id = an.archive(self.env)
        an.delete_archive(set_id, self.env)
        self.assertEqual(an.read_lines(an.archives_path(self.env)), [])

    def test_write_is_atomic_no_temp_left(self):
        self.add()
        self.assertEqual(os.listdir(an.state_dir(self.env)), ["annotations.jsonl"])


class Draft(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {"XDG_STATE_HOME": tmp.name}
        self.meta = ["s:1", "work", "b:1", "tab", "/cwd"]

    def write(self, path, comment):
        with open(path, "a", encoding="utf-8") as f:
            f.write(comment)

    def test_draft_quotes_selection_above_marker(self):
        text = an.format_draft("a\nb")
        self.assertEqual(text, f"> a\n> b\n\n{an.MARKER}\n\n")
        self.assertEqual(an.parse_draft(text), "")

    def test_no_selection_shows_hint(self):
        self.assertTrue(an.format_draft("  \n").startswith("> (nothing selected"))

    def test_parse_takes_everything_after_marker_trimmed(self):
        text = f"> quoted\n\n{an.MARKER}\n\n first\n\n  second \n\n"
        self.assertEqual(an.parse_draft(text), "first\n\n  second")

    def test_quote_cannot_fake_marker_and_missing_marker_fails(self):
        self.assertEqual(an.parse_draft(an.format_draft(an.MARKER) + "ok"), "ok")
        with self.assertRaises(an.AnnotateError):
            an.parse_draft("> quoted\nno marker")

    def test_new_draft_adds_annotation_and_empty_cancels(self):
        path = an.draft_for_new("sel\x1b", self.meta, self.env)
        self.assertFalse(an.finish_draft(path, self.env))
        self.assertEqual(an.read_lines(an.active_path(self.env)), [])
        self.write(path, "line1\nline2\n")
        self.assertTrue(an.finish_draft(path, self.env))
        row = an.read_lines(an.active_path(self.env))[0]
        self.assertEqual((row["comment"], row["selected_text"], row["session"], row["cwd"]), ("line1\nline2", "sel", "work", "/cwd"))

    def test_edit_existing_prefills_and_updates(self):
        ann_id = an.add("sel", "old", env=self.env)
        path = an.draft_for_existing(ann_id, self.env)
        self.assertEqual(an.parse_draft(open(path, encoding="utf-8").read()), "old")
        self.write(path, "\nmore")
        an.finish_draft(path, self.env)
        rows = an.read_lines(an.active_path(self.env))
        self.assertEqual([(r["id"], r["comment"]) for r in rows], [(ann_id, "old\nmore")])

    def test_remove_draft_deletes_both_files(self):
        path = an.draft_for_new("", self.meta, self.env)
        an.remove_draft(path)
        self.assertEqual(os.listdir(an.drafts_dir(self.env)), [])


class Format(unittest.TestCase):
    def ann(self, sel, comment="Check it.", session="api", title="server"):
        return {"selected_text": sel, "comment": comment, "session": session, "title": title}

    def test_single_line(self):
        md = an.format_markdown([self.ann(" foo bar \n")])
        self.assertEqual(md, '# Annotations on terminal selections\n\n## Annotation 1 (api / server)\nComment on: "foo bar"\n> Check it.\n')

    def test_multiline_fence_and_multiline_comment(self):
        md = an.format_markdown([self.ann("a\nb", "one\ntwo", "", "")])
        self.assertIn("## Annotation 1\nComment on:\n```\na\nb\n```\n> one\n> two\n", md)

    def test_fence_longer_than_backtick_runs(self):
        self.assertEqual(an.fence_for("a ```` b `"), "`````")
        self.assertEqual(an.fence_for("no ticks"), "```")
        md = an.format_markdown([self.ann("x\n```\ny")])
        self.assertIn("````\nx\n```\ny\n````", md)

    def test_numbering(self):
        md = an.format_markdown([self.ann("a"), self.ann("b")])
        self.assertIn("## Annotation 2", md)

    def test_sanitize_strips_control_chars(self):
        self.assertEqual(an.sanitize("safe\x1b[2J\tt\x00x\r\nn\x7f"), "safe[2J    tx\nn")
        self.assertEqual(an.sanitize("a\rb\r\nc"), "ab\nc")


class Escape(unittest.TestCase):
    def test_list_fields_escaped(self):
        row = {"id": "i", "comment": "a\tb\nc\\d", "selected_text": "s", "title": "", "block_id": "b", "session_id": "s"}
        self.assertEqual(an.format_list([row]), "i\ta\\tb\\nc\\\\d\ts\t\tb\ts\n")


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {**os.environ, "XDG_STATE_HOME": tmp.name}

    def cli(self, *args, stdin="", ok=True):
        r = subprocess.run([sys.executable, str(ROOT / "bin" / "annotate"), *args], input=stdin, capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return r.stdout if ok else r.stderr

    def test_end_to_end(self):
        ann_id = self.cli("add", "why?\nreally", "s", "work", "b", "tab", "/c", stdin="line1\nline2\ttab\n").strip()
        listed = self.cli("list")
        self.assertEqual(listed.count("\n"), 1)
        self.assertEqual(listed.split("\t")[:3], [ann_id, "why?\\nreally", "line1\\nline2    tab\\n"])
        md = self.cli("md", ann_id)
        self.assertIn("```\nline1\nline2    tab\n```\n> why?\n> really\n", md)
        set_id = self.cli("archive").strip()
        self.assertEqual(self.cli("list"), "")
        self.assertEqual(self.cli("sets").split("\t")[0], set_id)
        self.assertIn("## Annotation 1", self.cli("md-set", set_id))
        self.cli("restore", set_id)
        self.assertEqual(self.cli("sets"), "")
        self.assertIn(ann_id, self.cli("list"))

    def test_errors_exit_nonzero(self):
        self.assertIn("no annotations", self.cli("md", ok=False))
        self.assertIn("Usage", self.cli("bogus", ok=False))


    def test_comment_without_selection(self):
        self.cli("add", "general note", "", "", "", "", "", stdin="")
        md = self.cli("md")
        self.assertIn("> general note", md)
        self.assertNotIn("Comment on", md)


class EditCommand(unittest.TestCase):
    """`annotate edit` with a fake nvim on PATH that appends $FAKE_COMMENT and exits $FAKE_RC."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        bin_dir = Path(tmp.name) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "nvim"
        fake.write_text('#!/bin/sh\nfor last; do :; done\nprintf "%s" "$FAKE_COMMENT" >> "$last"\nexit ${FAKE_RC:-0}\n')
        fake.chmod(0o755)
        self.env = {**os.environ, "XDG_STATE_HOME": tmp.name, "PATH": f"{bin_dir}:{os.environ['PATH']}", "EDITOR": "code"}

    def run_cli(self, *args, stdin="", **env):
        r = subprocess.run([sys.executable, str(ROOT / "bin" / "annotate"), *args], input=stdin, capture_output=True, text=True, env={**self.env, **env})
        return r

    def draft(self):
        return self.run_cli("draft", "new", "s", "work", "b", "tab", "/c", stdin="picked").stdout.strip()

    def test_comment_is_stored_and_draft_removed(self):
        draft = self.draft()
        r = self.run_cli("edit", draft, FAKE_COMMENT="multi\nline")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("> multi\n> line", self.run_cli("md").stdout)
        self.assertFalse(os.path.exists(draft) or os.path.exists(draft + ".json"))

    def test_empty_comment_and_editor_failure_cancel(self):
        for env in ({"FAKE_COMMENT": "  "}, {"FAKE_COMMENT": "typed", "FAKE_RC": "1"}):
            draft = self.draft()
            self.assertEqual(self.run_cli("edit", draft, **env).returncode, 0)
            self.assertFalse(os.path.exists(draft))
        self.assertIn("no annotations", self.run_cli("md").stderr)

    def test_bad_editor_keeps_draft(self):
        draft = self.draft()
        r = self.run_cli("edit", draft, EDITOR="vim 'unterminated")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(os.path.exists(draft))

    def test_discard_removes_draft(self):
        draft = self.draft()
        self.assertEqual(self.run_cli("discard", draft).returncode, 0)
        self.assertFalse(os.path.exists(draft) or os.path.exists(draft + ".json"))

    def test_store_failure_keeps_draft(self):
        draft = self.draft()
        os.remove(draft + ".json")
        r = self.run_cli("edit", draft, FAKE_COMMENT="typed")
        self.assertEqual(r.returncode, 1)
        self.assertIn(draft, r.stderr)
        self.assertIn("typed", open(draft, encoding="utf-8").read())


class LuaSmoke(unittest.TestCase):
    @unittest.skipUnless(shutil.which("luajit"), "luajit (Lua 5.1 runtime) not installed")
    def test_helpers_run_on_lua51(self):
        r = subprocess.run(["luajit", str(ROOT / "tests" / "smoke.lua"), str(ROOT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
