import argparse
from pathlib import Path
import sys

from pypdfium2 import PdfiumError

from .core import inspect_pdf, parse_threshold


def main(argv=None):
    parser = argparse.ArgumentParser(prog="figpreflight")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check raster images in a PDF")
    check.add_argument("pdf", type=Path)
    check.add_argument("--ppi", type=parse_threshold, default=300, help="minimum PPI (default: 300)")
    check.add_argument("--all", action="store_true", help="also show images at or above the threshold")
    commands.add_parser("gui", help="open the manuscript history desktop")
    commands.add_parser("pdf-gui", help="open the standalone PDF checker")
    from .paper_cli import configure
    configure(commands.add_parser("paper", help="version a manuscript folder"))
    args = parser.parse_args(argv)

    if args.command == "paper":
        from .paper_cli import run
        return run(args)
    if args.command == "gui":
        from .paper_gui import launch
        launch()
        return 0
    if args.command == "pdf-gui":
        from .gui import launch

        launch()
        return 0

    try:
        report = inspect_pdf(args.pdf, args.ppi)
    except (OSError, PdfiumError, ValueError) as error:
        print(f"Cannot check PDF: {error}", file=sys.stderr)
        return 2

    return print_report(report, args.all)


def print_report(report, show_all=False):
    warnings = report.warnings
    print(
        f"{report.pages} page(s), {len(report.images)} raster placement(s), "
        f"{len(warnings)} below {report.threshold:g} PPI"
    )
    if not report.images:
        print("No raster images detected; vector artwork was not checked.")
    for image in report.images if show_all else warnings:
        x, y = image.ppi
        low = min(x, y) < report.threshold
        width, height = image.pixels
        need_w, need_h = image.needed_pixels(report.threshold)
        label = "LOW" if low else "OK "
        print(
            f"{label}  page {image.page}, image {image.index}: "
            f"{x:.1f} x {y:.1f} PPI ({width} x {height} px)"
            + (f"; needs {need_w} x {need_h} px at this size" if low else "")
        )
    return int(bool(warnings))
