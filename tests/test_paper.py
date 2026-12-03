from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile

from figpreflight.cli import main
from figpreflight.history import HistoryError, Project
from figpreflight.paper import W, describe_changes, preflight


def word(*paragraphs):
    stream = BytesIO()
    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<w:document xmlns:w="{W[1:-1]}"><w:body>{body}</w:body></w:document>'
    with ZipFile(stream, "w") as z:
        z.writestr("word/document.xml", xml)
    return stream.getvalue()


class ManuscriptTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = self.base / "论文目录"
        self.root.mkdir()
        self.project = Project.init(self.root)

    def test_history_diff_and_restore(self):
        doc = self.root / "稿件.docx"
        first = word("原有结论", "保持原文")
        doc.write_bytes(first)
        media = self.root / "图"
        media.mkdir()
        (media / "image.png").write_bytes(b"source image")
        (self.root / "~$稿件.docx").write_bytes(b"lock")
        start = self.project.save("初稿")
        self.project.tag("submission-v1", start)
        with self.assertRaisesRegex(HistoryError, "No files changed"):
            self.project.save("duplicate")
        doc.write_bytes(word("修订结论", "保持原文"))
        (media / "image.png").unlink()
        (self.root / "答复.md").write_text("已修改", encoding="utf-8")
        current = "\n".join(describe_changes(self.project, "submission-v1", "work", True))
        self.assertIn("-原有结论", current)
        self.assertIn("+修订结论", current)
        self.assertIn("D  图/image.png", current)
        self.assertIn("A  答复.md", current)
        second = self.project.save("修订稿")
        self.assertEqual([s["id"] for s in self.project.log()], [second, start])
        self.assertEqual(self.project.log()[1]["tags"], "submission-v1")
        self.assertEqual(self.project.files(start[:12]), ("图/image.png", "稿件.docx"))
        self.assertEqual(self.project.read("submission-v1", "稿件.docx"), first)
        self.assertEqual(list(self.project.changes()), [])
        revision = self.project.restore(start[:12], self.base / "恢复")
        self.assertEqual((revision / "稿件.docx").read_bytes(), first)
        self.assertFalse((revision / "~$稿件.docx").exists())
        self.assertFalse((revision / "答复.md").exists())
        self.assertNotEqual(doc.read_bytes(), first)
        with self.assertRaisesRegex(HistoryError, "already exists"):
            self.project.restore(start, revision)
        with self.assertRaisesRegex(HistoryError, "outside"):
            self.project.restore(start, self.root / "new")

    def test_deduplicates_and_backs_up(self):
        a = self.root / "a.txt"
        b = self.root / "b.txt"
        a.write_bytes(b"shared content")
        b.write_bytes(b"shared content")
        one = self.project.save("one")
        a.write_bytes(b"changed")
        two = self.project.save("two")
        copy = self.project.backup(self.base / "history.sqlite3")
        with sqlite3.connect(copy) as con:
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(con.execute("SELECT count(*) FROM blobs").fetchone()[0], 2)
            self.assertEqual(con.execute("SELECT id FROM versions ORDER BY seq").fetchall(), [(one,), (two,)])
        with self.assertRaises(FileExistsError):
            self.project.backup(copy)

    def test_empty_path_discovery_and_milestone(self):
        with self.assertRaisesRegex(HistoryError, "no manuscript files"):
            self.project.save("empty")
        child = self.root / "figures"
        child.mkdir()
        self.assertEqual(Project.find(child).root, self.root)
        with self.assertRaisesRegex(HistoryError, "inside"):
            Project.init(child)
        (child / "note.md").write_text("notes")
        self.project.save("initial")
        self.project.tag("Review-1")
        with self.assertRaisesRegex(HistoryError, "already exists"):
            self.project.tag("review-1")
        with self.assertRaisesRegex(HistoryError, "Unsupported"):
            self.project.read("latest", "../outside")

    def test_pinned_pdf_and_legacy_cli(self):
        pdf = Path(__file__).resolve().parents[1] / "examples" / "sample-submission.pdf"
        current = self.root / "submission.pdf"
        current.write_bytes(pdf.read_bytes())
        saved = self.project.save("submission PDF")
        current.write_bytes(b"not a pdf now")
        report = preflight(self.project, saved, current.name)
        self.assertEqual([round(i.ppi[0]) for i in report.images], [450, 120])
        self.assertEqual(len(report.warnings), 1)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["paper", "--project", str(self.root), "preflight", saved, current.name]), 1)
        self.assertIn("120.0 x 120.0", output.getvalue())

    def test_cli_entrypoint_status_save_diff(self):
        doc = self.root / "notes.md"
        doc.write_text("old\n", encoding="utf-8")
        args = ["paper", "--project", str(self.root)]
        sysout, syserr = StringIO(), StringIO()
        with redirect_stdout(sysout), redirect_stderr(syserr):
            self.assertEqual(main(args + ["status"]), 0)
            self.assertEqual(main(args + ["save", "-m", "initial"]), 0)
            doc.write_text("new\n", encoding="utf-8")
            self.assertEqual(main(args + ["diff"]), 0)
            self.assertEqual(main(args + ["restore", "missing", str(self.base / "missing")]), 2)
        self.assertIn("-old\n+new\n", sysout.getvalue())
        self.assertIn("Version not found", syserr.getvalue())

    def test_word_table_and_invalid_docx(self):
        data = BytesIO()
        xml = (f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:tbl><w:tr><w:tc>'
               '<w:p><w:r><w:t>表格正文</w:t></w:r></w:p>'
               '</w:tc></w:tr></w:tbl></w:body></w:document>')
        with ZipFile(data, "w") as z:
            z.writestr("word/document.xml", xml)
        doc = self.root / "paper.docx"
        doc.write_bytes(word("before"))
        self.project.save("before")
        doc.write_bytes(data.getvalue())
        self.assertIn("+表格正文", "\n".join(describe_changes(self.project, detail=True)))
        doc.write_bytes(b"not an archive")
        self.assertIn("Text preview unavailable", "\n".join(describe_changes(self.project, detail=True)))

    def test_symlinks_are_not_snapshotted(self):
        outside = self.base / "outside.txt"
        outside.write_text("not part of the project")
        link = self.root / "link.txt"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("platform cannot create symlinks for this test")
        (self.root / "inside.txt").write_text("part of the project")
        v = self.project.save("only real project files")
        self.assertEqual(self.project.files(v), ("inside.txt",))
