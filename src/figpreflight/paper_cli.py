"""Command line interface for local manuscript history."""
from pathlib import Path
import sqlite3
import sys

from pypdfium2 import PdfiumError

from .core import parse_threshold
from .history import HistoryError, Project
from .paper import describe_changes, preflight
from .revision_report import export_report


def configure(parser):
    parser.add_argument("--project", default=Path.cwd(), type=Path, help="manuscript folder or a subfolder")
    commands = parser.add_subparsers(dest="paper_command", required=True)
    commands.add_parser("init", help="initialize an existing folder")
    save = commands.add_parser("save", help="save a snapshot")
    save.add_argument("-m", "--message", required=True)
    save.add_argument("--files", nargs="+", metavar="PATH",
                      help="save only these changed paths, including deletions")
    commands.add_parser("log", help="show revision history")
    commands.add_parser("status", help="compare current files with the latest snapshot")
    diff = commands.add_parser("diff", help="compare saved revisions or current files")
    diff.add_argument("before", nargs="?", default="latest")
    diff.add_argument("after", nargs="?", default="work")
    diff.add_argument("--summary", action="store_true")
    report = commands.add_parser("report", help="export a Markdown report between two saved versions")
    report.add_argument("before")
    report.add_argument("after")
    report.add_argument("destination", type=Path)
    report.add_argument("--include-text", action="store_true", help="include manuscript text differences")
    restore = commands.add_parser("restore", help="recover into a new folder without overwriting")
    restore.add_argument("version")
    restore.add_argument("destination", type=Path)
    tag = commands.add_parser("tag", help="name a milestone without changing its contents")
    tag.add_argument("name")
    tag.add_argument("version", nargs="?", default="latest")
    check = commands.add_parser("preflight", help="check an exact PDF in a saved snapshot")
    check.add_argument("version")
    check.add_argument("pdf")
    check.add_argument("--ppi", type=parse_threshold, default=300)
    bundle = commands.add_parser("export", help="export selected files of a saved version as ZIP")
    bundle.add_argument("version")
    bundle.add_argument("destination", type=Path)
    selection = bundle.add_mutually_exclusive_group(required=True)
    selection.add_argument("--files", nargs="+", metavar="PATH", help="paths relative to manuscript folder")
    selection.add_argument("--all", action="store_true", help="include all files in the selected snapshot")
    backup = commands.add_parser("backup", help="copy history to a new SQLite file")
    backup.add_argument("destination", type=Path)


def run(args):
    action = args.paper_command
    try:
        if action == "init":
            project = Project.init(args.project)
            print(f"Manuscript history initialized: {project.root}")
            return 0
        project = Project.find(args.project)
        if action == "save":
            print(f"Saved {project.save(args.message, args.files)[:12]}")
        elif action == "log":
            entries = project.log()
            if not entries:
                print("No versions saved.")
            for v in entries:
                tags = f" [{v['tags']}]" if v["tags"] else ""
                print(f"{v['id'][:12]}  {v['date']}{tags}  {v['message']}")
        elif action == "status":
            _, rows = project.pending()
            if not rows:
                print("No differences.")
            for kind, name in rows:
                print(f"{kind}  {name}")
        elif action == "diff":
            before = getattr(args, "before", "latest")
            after = getattr(args, "after", "work")
            detail = not args.summary
            found = False
            for line in describe_changes(project, before, after, detail):
                found = True
                print(line)
            if not found:
                print("No differences.")
        elif action == "report":
            path = export_report(project, args.before, args.after, args.destination, args.include_text)
            print(f"Exported revision report: {path}")
        elif action == "restore":
            print(f"Restored files to: {project.restore(args.version, args.destination)}")
        elif action == "tag":
            project.tag(args.name, args.version)
            print(f"Milestone: {args.name}")
        elif action == "export":
            print(f"Exported ZIP: {project.export_zip(args.version, args.destination, args.files)}")
        elif action == "backup":
            print(f"History backed up to: {project.backup(args.destination)}")
        elif action == "preflight":
            report = preflight(project, args.version, args.pdf, args.ppi)
            from .cli import print_report

            return print_report(report)
    except (OSError, sqlite3.Error, HistoryError, PdfiumError, ValueError) as error:
        print(f"Cannot complete manuscript operation: {error}", file=sys.stderr)
        return 2
    return 0
