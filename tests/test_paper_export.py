from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from figpreflight.cli import main
from figpreflight.history import HistoryError, Project


class SubmissionZipTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "稿件"
        self.root.mkdir()
        self.project = Project.init(self.root)
        (self.root / "图").mkdir()
        (self.root / "图" / "图 1.png").write_bytes(b"original picture")
        (self.root / "稿件.docx").write_bytes(b"original text")
        (self.root / "内部笔记.md").write_bytes(b"do not submit")
        self.version = self.project.save("投稿版")
        self.project.tag("submission-v1")
        (self.root / "稿件.docx").write_bytes(b"newer text")
        (self.root / "新版才有.pdf").write_bytes(b"new")
        (self.root / "图" / "图 1.png").unlink()

    def test_selected_files_are_pinned_and_no_history_is_included(self):
        path = self.base / "投稿.zip"
        names = ["稿件.docx", "图/图 1.png", "稿件.docx"]
        self.assertEqual(self.project.export_zip("submission-v1", path, names), path)
        with ZipFile(path) as archive:
            self.assertEqual(archive.namelist(), ["图/图 1.png", "稿件.docx"])
            self.assertEqual(archive.read("图/图 1.png"), b"original picture")
            self.assertEqual(archive.read("稿件.docx"), b"original text")
            self.assertIsNone(archive.testzip())
        other = self.base / "同一历史.zip"
        self.project.export_zip(self.version, other, reversed(names))
        self.assertEqual(path.read_bytes(), other.read_bytes())

    def test_bad_selection_and_existing_output_are_not_changed(self):
        destination = self.base / "invalid.zip"
        for selection in ([], ["新版才有.pdf"], ["../other.docx"]):
            with self.subTest(selection=selection), self.assertRaises(HistoryError):
                self.project.export_zip(self.version, destination, selection)
            self.assertFalse(destination.exists())
        with self.assertRaisesRegex(HistoryError, "outside"):
            self.project.export_zip(self.version, self.root / "inside.zip")
        destination.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.project.export_zip(self.version, destination)
        self.assertEqual(destination.read_bytes(), b"existing")

    def test_failed_integrity_check_leaves_no_partial_archive(self):
        with sqlite3.connect(self.project.db) as conn:
            conn.execute("UPDATE blobs SET data = ? WHERE data = ?", (b"damaged", b"original text"))
        broken = self.base / "broken.zip"
        with self.assertRaisesRegex(HistoryError, "missing or damaged"):
            self.project.export_zip(self.version, broken)
        self.assertFalse(broken.exists())

    def test_cli_explicit_selection_or_all_required(self):
        args = ["paper", "--project", str(self.root), "export", "submission-v1"]
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as error:
                main(args + [str(self.base / "none.zip")])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(main(args + [str(self.base / "selected.zip"), "--files", "稿件.docx"]), 0)
            self.assertEqual(main(args + [str(self.base / "all.zip"), "--all"]), 0)
        with ZipFile(self.base / "selected.zip") as archive:
            self.assertEqual(archive.namelist(), ["稿件.docx"])
        with ZipFile(self.base / "all.zip") as archive:
            self.assertEqual(archive.namelist(), ["内部笔记.md", "图/图 1.png", "稿件.docx"])

    def test_cross_platform_file_collision(self):
        for filename in ("Figure.txt", "figure.TXT"):
            (self.root / filename).write_bytes(b"duplicate")
        if len([p for p in self.root.iterdir() if p.name.casefold() == "figure.txt"]) < 2:
            self.skipTest("this filesystem is case insensitive")
        revision = self.project.save("case sensitive project")
        with self.assertRaisesRegex(HistoryError, "Case-insensitive"):
            self.project.export_zip(revision, self.base / "collision.zip")
        self.assertFalse((self.base / "collision.zip").exists())


if __name__ == "__main__":
    unittest.main()
