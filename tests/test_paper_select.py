from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from figpreflight.cli import main
from figpreflight.history import HistoryError, Project


class SelectiveHistoryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "稿件"
        self.root.mkdir()
        self.project = Project.init(self.root)

    def put(self, name, text):
        p = self.root / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(text)

    def test_selected_deletion_and_modification_leave_other_edits(self):
        self.put("稿件.docx", b"original")
        self.put("答复.md", b"original answer")
        self.put("旧图.png", b"old figure")
        first = self.project.save("初稿")
        self.put("稿件.docx", b"revision")
        self.put("答复.md", b"new answer")
        self.put("新图.png", b"new figure")
        (self.root / "旧图.png").unlink()
        base, changes = self.project.pending()
        self.assertEqual(base, first)
        self.assertEqual(dict((name, action) for action, name in changes),
                         {"新图.png": "A", "旧图.png": "D", "答复.md": "M", "稿件.docx": "M"})
        selected = self.project.save("修订正文和删除旧图", ["稿件.docx", "旧图.png", "稿件.docx"],
                                     expected_base=base,
                                     expected_changes={name: kind for kind, name in changes})
        self.assertEqual(set(self.project.files(selected)), {"答复.md", "稿件.docx"})
        self.assertEqual(self.project.read(selected, "答复.md"), b"original answer")
        self.assertEqual(self.project.read(selected, "稿件.docx"), b"revision")
        self.assertEqual(self.project.read(first, "旧图.png"), b"old figure")
        self.assertEqual((self.root / "答复.md").read_bytes(), b"new answer")
        self.assertEqual((self.root / "新图.png").read_bytes(), b"new figure")
        self.assertEqual(self.project.pending(), (selected, (("A", "新图.png"), ("M", "答复.md"))))
        self.project.save("保存余下修改")
        self.assertEqual(self.project.pending()[1], ())

    def test_first_partial_save_and_explicit_selection_errors(self):
        self.put("main.tex", b"paper")
        self.put("notes.md", b"private note")
        base, rows = self.project.pending()
        self.assertIsNone(base)
        self.assertEqual(rows, (("A", "main.tex"), ("A", "notes.md")))
        with self.assertRaisesRegex(HistoryError, "not found"):
            self.project.save("bad path", ["main.tex", "typo.tex"])
        self.assertEqual(self.project.log(), [])
        first = self.project.save("初稿", ["main.tex"], expected_base=None)
        self.assertEqual(self.project.files(first), ("main.tex",))
        with self.assertRaisesRegex(HistoryError, "No files changed"):
            self.project.save("unchanged", ["main.tex"])
        with self.assertRaisesRegex(HistoryError, "at least one"):
            self.project.save("empty selection", [])
        self.assertEqual(self.project.pending()[1], (("A", "notes.md"),))

    def test_stale_base_or_action_cannot_save_from_old_selection(self):
        self.put("main.tex", b"draft")
        initial = self.project.save("initial")
        self.put("main.tex", b"revision")
        base, rows = self.project.pending()
        self.put("extra.md", b"other file")
        latest = self.project.save("another save", ["extra.md"])
        self.assertNotEqual(initial, latest)
        with self.assertRaisesRegex(HistoryError, "Another version"):
            self.project.save("stale", ["main.tex"], expected_base=base)
        base, rows = self.project.pending()
        (self.root / "main.tex").unlink()
        with self.assertRaisesRegex(HistoryError, "status changed"):
            self.project.save("stale selection", ["main.tex"], expected_base=base,
                              expected_changes={name: kind for kind, name in rows})
        self.assertEqual(self.project.read(latest, "main.tex"), b"draft")

    def test_path_type_changes_require_both_sides(self):
        self.put("figures", b"a file")
        old = self.project.save("before")
        (self.root / "figures").unlink()
        self.put("figures/new.png", b"new figure")
        with self.assertRaisesRegex(HistoryError, "Select both"):
            self.project.save("incomplete move", ["figures/new.png"])
        self.assertEqual(self.project.log()[0]["id"], old)
        new = self.project.save("complete move", ["figures", "figures/new.png"])
        self.assertEqual(self.project.files(new), ("figures/new.png",))
        path = self.project.restore(new, self.base / "restored")
        self.assertEqual((path / "figures" / "new.png").read_bytes(), b"new figure")

    def test_cli_status_and_save_files(self):
        self.put("正文.tex", b"paper")
        self.put("回信.md", b"answer")
        args = ["paper", "--project", str(self.root)]
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main(args + ["status"]), 0)
            self.assertEqual(main(args + ["save", "-m", "paper only", "--files", "正文.tex"]), 0)
            self.assertEqual(main(args + ["status"]), 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[:2], ["A  回信.md", "A  正文.tex"])
        self.assertTrue(lines[2].startswith("Saved "))
        self.assertEqual(lines[3:], ["A  回信.md"])
        self.assertEqual(err.getvalue(), "")
