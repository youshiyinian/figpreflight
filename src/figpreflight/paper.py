"""Manuscript review and snapshot PDF preflight shared by CLI and desktop."""
from difflib import unified_diff
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .history import HistoryError

TEXT = {".md", ".txt", ".tex", ".bib", ".csv", ".tsv", ".rst", ".json", ".yaml", ".yml", ".xml"}
LIMIT = 8 * 1024 * 1024
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _word_lines(data):
    with ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > LIMIT:
            raise ValueError("document text exceeds preview limit")
        xml = archive.read(info)
    if b"<!DOCTYPE" in xml.upper():
        raise ValueError("unexpected XML document type")
    doc = ElementTree.fromstring(xml)
    body = doc.find(W + "body")
    if body is None:
        raise ValueError("missing document body")
    lines = []
    for p in body.iter(W + "p"):
        value = []
        for child in p.iter():
            if child.tag == W + "t":
                value.append(child.text or "")
            elif child.tag == W + "tab":
                value.append("\t")
            elif child.tag in (W + "br", W + "cr"):
                value.append("\n")
        flat = "".join(value)
        lines.extend(flat.split("\n"))
    return lines


def _lines(data, suffix):
    if data is None:
        return []
    if len(data) > LIMIT:
        raise ValueError("file exceeds preview limit")
    if suffix == ".docx":
        return _word_lines(data)
    return data.decode("utf-8-sig").splitlines()


def describe_changes(project, before="latest", after="work", detail=False, short_labels=False):
    left, right = (before[:12], after[:12]) if short_labels else (before, after)
    for kind, name, old, new in project.changes(before, after, detail):
        yield f"{kind}  {name}"
        if not detail:
            continue
        suffix = Path(name).suffix.lower()
        if suffix not in TEXT | {".docx"}:
            yield "   Binary file: content differs; no text preview."
            continue
        try:
            lines = unified_diff(_lines(old, suffix), _lines(new, suffix),
                                 fromfile=f"{left}/{name}", tofile=f"{right}/{name}", lineterm="")
            line = next(lines, None)
            if line is None:
                yield "   Main text unchanged; formatting, media, markup or other content may differ."
            else:
                yield line
                yield from lines
        except (ValueError, BadZipFile, KeyError, RuntimeError, NotImplementedError, ElementTree.ParseError):
            yield "   Text preview unavailable; file change is still recorded."


def preflight(project, ref, name, threshold=300):
    if Path(name).suffix.lower() != ".pdf":
        raise HistoryError("Choose a PDF path from the saved version.")
    from .core import inspect_pdf

    with TemporaryDirectory() as temp:
        path = Path(temp) / "snapshot.pdf"
        path.write_bytes(project.read(ref, name))
        return inspect_pdf(path, threshold)
