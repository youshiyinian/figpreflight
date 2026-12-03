"""Create a synthetic Word submission and optionally export it with Word."""

import argparse
from pathlib import Path

from docx import Document
from docx.shared import Inches
from PIL import Image, ImageDraw


def plot(path: Path, pixels: int):
    image = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.line((120, 70, 120, 510, 1100, 510), fill="#254054", width=7)
    for y in (135, 225, 315, 405):
        draw.line((124, y, 1100, y), fill="#d9e1e5", width=3)
    for point in ([(170, 440), (375, 360), (580, 310), (785, 207), (990, 155)],
                  [(170, 480), (375, 425), (580, 360), (785, 340), (990, 310)]):
        color = "#15736e" if point[0][1] == 440 else "#b45630"
        draw.line(point, fill=color, width=10)
        for x, y in point:
            draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill=color)
    image.resize((pixels, pixels // 2), Image.Resampling.LANCZOS).save(path)


def build_demo(folder, export):
    folder.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading("Synthetic submission figures", 0)
    doc.add_paragraph("Both figures are placed at four inches wide.")
    for number, width in enumerate((1800, 480), 1):
        png = folder / f"fig{number}.png"
        plot(png, width)
        doc.add_picture(str(png), width=Inches(4))
        doc.add_paragraph(f"Figure {number}. Synthetic data, source width {width} pixels.")
    source = folder / "sample.docx"
    doc.save(source)
    if export:
        from win32com.client import DispatchEx

        word = DispatchEx("Word.Application")
        if word.Name.casefold() != "microsoft word":
            raise SystemExit(
                "Word.Application is not Microsoft Word. Export sample.docx manually."
            )
        word.Visible = False
        word.DisplayAlerts = 0
        try:
            opened = word.Documents.Open(str(source), ReadOnly=True)
            try:
                for name, optimize in (("standard", 0), ("minimum-size", 1)):
                    opened.ExportAsFixedFormat(str(folder / f"{name}.pdf"), 17, False, optimize)
            finally:
                opened.Close(False)
        finally:
            word.Quit(False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path(".demo"))
    parser.add_argument("--export", action="store_true", help="export using Microsoft Word on Windows")
    args = parser.parse_args()
    build_demo(args.dir.resolve(), args.export)
