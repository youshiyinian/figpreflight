from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from figpreflight.cli import main
from figpreflight.core import inspect_pdf, render_preview


class InspectPdfTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "manuscript.pdf"
        self.raster = ImageReader(Image.new("RGB", (800, 400), "#227a68"))

    def test_uses_display_size_and_counts_each_placement(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.drawImage(self.raster, 20, 200, width=144, height=72)
        pdf.drawImage(self.raster, 20, 20, width=288, height=144)
        pdf.showPage()
        pdf.drawString(20, 20, "Vector page")
        pdf.save()

        report = inspect_pdf(self.path)
        self.assertEqual(report.pages, 2)
        self.assertEqual([item.ppi for item in report.images], [(400, 400), (200, 200)])
        flagged, = report.warnings
        self.assertEqual((flagged.page, flagged.index), (1, 2))
        self.assertEqual(flagged.needed_pixels(300), (1200, 600))
        crop = render_preview(self.path, flagged)
        self.assertEqual(crop.size, (480, 240))
        self.assertEqual(crop.getpixel((30, 30)), (34, 122, 104))

    def test_rotation_nested_forms_and_nonuniform_scaling(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.beginForm("Inner", 0, 0, 72, 72)
        pdf.drawImage(self.raster, 0, 0, width=72, height=72)
        pdf.endForm()
        pdf.beginForm("Outer", 0, 0, 144, 72)
        pdf.scale(2, 1)
        pdf.doForm("Inner")
        pdf.endForm()
        pdf.translate(150, 80)
        pdf.rotate(90)
        pdf.scale(2, 1)
        pdf.doForm("Outer")
        pdf.save()

        report = inspect_pdf(self.path)
        image, = report.warnings
        self.assertEqual(image.ppi, (200, 400))
        self.assertEqual(image.needed_pixels(300), (1200, 300))
        self.assertEqual(render_preview(self.path, image).getpixel((15, 15)), (34, 122, 104))

    def test_inline_image_and_page_rotation(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.setPageRotation(90)
        pdf.drawInlineImage(Image.new("RGB", (200, 100), "#227a68"), 90, 160, 72, 36)
        pdf.save()
        image, = inspect_pdf(self.path).warnings
        self.assertEqual(image.ppi, (200, 200))
        preview = render_preview(self.path, image)
        self.assertEqual(preview.size, (72, 144))
        self.assertEqual(preview.getpixel((15, 15)), (34, 122, 104))

    def test_vector_only_and_off_page_image(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.rect(10, 10, 100, 60)
        pdf.drawImage(self.raster, 610, 20, width=288, height=144)
        pdf.save()
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["check", str(self.path)]), 0)
        self.assertIn("No raster images detected", output.getvalue())

    def test_cli_warning_and_invalid_pdf_exit_codes(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.drawImage(self.raster, 20, 20, width=288, height=144)
        pdf.save()
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["check", str(self.path)]), 1)
        self.assertIn("needs 1200 x 600 px", output.getvalue())
        with redirect_stderr(StringIO()) as error:
            self.assertEqual(main(["check", str(self.path.with_name("missing.pdf"))]), 2)
        self.assertIn("Cannot check PDF", error.getvalue())
        self.path.write_bytes(b"Broken PDF")
        with redirect_stderr(StringIO()):
            self.assertEqual(main(["check", str(self.path)]), 2)

    def test_threshold_boundary_and_invalid_thresholds(self):
        pdf = Canvas(str(self.path), pagesize=(600, 600))
        pdf.drawImage(self.raster, 20, 20, width=288, height=144)
        pdf.save()
        self.assertFalse(inspect_pdf(self.path, 200).warnings)
        self.assertTrue(inspect_pdf(self.path, 200.01).warnings)
        for value in (0, -1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inspect_pdf(self.path, value)
