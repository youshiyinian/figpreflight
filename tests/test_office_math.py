from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from figpreflight.cli import main
from figpreflight.history import Project
from figpreflight.office_math import M, STRICT_M, STRICT_W, W
from figpreflight.paper import _word_lines, diff_details


def run(value):
    return f"<m:r><m:t>{value}</m:t></m:r>"


def fraction(numerator, denominator):
    return f"<m:f><m:num>{run(numerator)}</m:num><m:den>{run(denominator)}</m:den></m:f>"


def document(equation, *, strict=False, display=False):
    word, math = (STRICT_W, STRICT_M) if strict else (W, M)
    inner = f"<m:oMath>{equation}</m:oMath>"
    if display:
        inner = f"<m:oMathPara><m:oMathParaPr/>{inner}</m:oMathPara>"
    xml = (f'<w:document xmlns:w="{word[1:-1]}" xmlns:m="{math[1:-1]}">'
           f'<w:body><w:p><w:r><w:t>周长 </w:t></w:r>{inner}<w:r><w:t>。</w:t></w:r>'
           '</w:p></w:body></w:document>')
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return stream.getvalue()


class OfficeMathTests(TestCase):
    def test_only_denominator_changed(self):
        old = document(fraction("C", "2π"))
        new = document(fraction("C", "π"))
        details = "\n".join(diff_details("稿件.docx", old, new, "before", "after"))
        self.assertIn("-周长 ⟦公式: (C)/(2π)⟧。", details)
        self.assertIn("+周长 ⟦公式: (C)/(π)⟧。", details)

    def test_identical_math_runs_different_structure(self):
        old = document(fraction("a", "b"))
        new = document(run("a") + run("b"))
        self.assertNotEqual(_word_lines(old), _word_lines(new))
        self.assertEqual(_word_lines(new), ["周长 ⟦公式: ab⟧。"])

    def test_root_scripts_display_and_strict_namespaces(self):
        square = f"<m:sSup><m:e>{run('x')}</m:e><m:sup>{run('2')}</m:sup></m:sSup>"
        root = f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/>' f'<m:e>{square}</m:e></m:rad>'
        data = document(root, strict=True, display=True)
        self.assertEqual(_word_lines(data), ["周长 ⟦公式: √((x)^(2))⟧。"])

    def test_run_format_and_run_splits_do_not_change_text_preview(self):
        old = document(run("2π"))
        new = document('<m:r><m:rPr><m:sty m:val="b"/></m:rPr><m:t>2</m:t></m:r>' + run("π"))
        self.assertEqual(_word_lines(old), _word_lines(new))

    def test_tracked_deleted_equation_is_not_displayed(self):
        old_equation = f"<w:del><m:oMath>{run('old content')}</m:oMath></w:del>"
        new_equation = f"<w:ins>{run('new content')}</w:ins>"
        lines = _word_lines(document(old_equation + new_equation))
        self.assertIn("new content", lines[0])
        self.assertNotIn("old content", lines[0])

    def test_cli_and_reports_share_math_preview_without_exposing_it_by_default(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "paper"
            root.mkdir()
            project = Project.init(root)
            manuscript = root / "稿件.docx"
            manuscript.write_bytes(document(fraction("C", "2π")))
            old = project.save("initial")
            manuscript.write_bytes(document(fraction("C", "π")))
            new = project.save("changed")
            cli = ["paper", "--project", str(root)]
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(cli + ["diff", old, new]), 0)
                self.assertEqual(main(cli + ["report", old, new, str(base / "summary.md")]), 0)
                self.assertEqual(main(cli + ["report", old, new, str(base / "details.md"), "--include-text"]), 0)
            self.assertIn("+周长 ⟦公式: (C)/(π)⟧。", out.getvalue())
            summary = (base / "summary.md").read_text(encoding="utf-8")
            self.assertIn("稿件.docx", summary)
            self.assertNotIn("π", summary)
            self.assertIn("+周长 ⟦公式: (C)/(π)⟧。", (base / "details.md").read_text(encoding="utf-8"))
