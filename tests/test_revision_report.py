from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from figpreflight.cli import main
from figpreflight.history import Project
from figpreflight.revision_report import export_report


class RevisionReportTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "论文"
        self.root.mkdir()
        self.project = Project.init(self.root)
        self.text = self.root / "正文.md"
        self.image = self.root / "图.png"
        self.deleted = self.root / "旧版.tex"
        self.added = self.root / "答复.md"
        self.text.write_text("不应外露的旧段落\n", encoding="utf-8")
        self.image.write_bytes(b"binary contents 1")
        self.deleted.write_bytes(b"removed private text")
        self.old = self.project.save("内部版本备注")
        self.project.tag("submission-v1")
        self.text.write_text("不应外露的新段落\n", encoding="utf-8")
        self.image.write_bytes(b"binary contents 2")
        self.deleted.unlink()
        self.added.write_text("同意审稿意见", encoding="utf-8")
        self.new = self.project.save("另一条内部备注")
        self.text.write_text("未保存的正文不应外露\n", encoding="utf-8")
        (self.root / "未保存.md").write_bytes(b"uncommitted")

    def test_summary_lists_every_type_but_omits_body_and_notes(self):
        out = export_report(self.project, "submission-v1", "latest", self.base / "报告.md")
        report = out.read_text(encoding="utf-8")
        for expected in (self.old, self.new, "新增 1 项，修改 2 项，删除 1 项",
                         "答复.md", "图.png", "正文.md", "旧版.tex"):
            self.assertIn(expected, report)
        for hidden in ("外露", "removed private", "binary contents", "内部版本备注", "未保存.md"):
            self.assertNotIn(hidden, report)
        self.assertNotIn(str(self.root), report)

    def test_detailed_report_only_shows_saved_text_diffs(self):
        output = export_report(self.project, self.old, self.new, self.base / "全文.md", include_text=True)
        report = output.read_text(encoding="utf-8")
        self.assertIn("-不应外露的旧段落", report)
        self.assertIn("+不应外露的新段落", report)
        self.assertIn("二进制文件已变更", report)
        self.assertNotIn("binary contents", report)
        self.assertNotIn("未保存的正文", report)

    def test_docx_text_and_markdown_fences(self):
        doc = self.root / "论文.docx"
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>Word 正文片段</w:t></w:r></w:p></w:body></w:document>')
        with ZipFile(doc, "w") as archive:
            archive.writestr("word/document.xml", xml)
        self.text.write_text("```````\n正文\n", encoding="utf-8")
        v = self.project.save("Word example")
        out = export_report(self.project, self.new, v, self.base / "safe.md", True)
        text = out.read_text(encoding="utf-8")
        self.assertIn("+Word 正文片段", text)
        self.assertIn("````````diff", text)

    def test_requires_two_snapshots_and_refuses_overwrite(self):
        out = self.base / "existing.md"
        out.write_text("keep")
        with self.assertRaises(FileExistsError):
            export_report(self.project, self.old, self.new, out)
        self.assertEqual(out.read_text(), "keep")
        for old, new, filename in ((self.old, self.new, "bad.txt"), (self.new, self.new, "same.md"),
                                    (self.new, "work", "working.md")):
            target = self.base / filename
            with self.assertRaises(ValueError):
                export_report(self.project, old, new, target)
            self.assertFalse(target.exists())
        with self.assertRaisesRegex(ValueError, "outside"):
            export_report(self.project, self.old, self.new, self.root / "no.md")

    def test_large_detail_is_truncated_explicitly(self):
        self.text.write_text("\n".join(f"Changed line {i}" for i in range(800)), encoding="utf-8")
        v = self.project.save("many lines")
        out = export_report(self.project, self.new, v, self.base / "large.md", True)
        body = out.read_text(encoding="utf-8")
        self.assertIn("前 500 行差异", body)
        self.assertNotIn("Changed line 799", body)

    def test_cli_writes_summary_by_default(self):
        out, err = StringIO(), StringIO()
        args = ["paper", "--project", str(self.root), "report", "submission-v1", "latest"]
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main(args + [str(self.base / "created.md")]), 0)
            self.assertEqual(main(args + [str(self.base / "created.md")]), 2)
        self.assertIn("Exported revision report", out.getvalue())
        self.assertIn("Cannot complete manuscript operation", err.getvalue())
        self.assertNotIn("不应外露的", (self.base / "created.md").read_text(encoding="utf-8"))
