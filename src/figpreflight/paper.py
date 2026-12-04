"""Manuscript review and snapshot PDF preflight shared by CLI and desktop."""
from difflib import unified_diff
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .history import HistoryError
from .office_math import MATH_ROOTS, STRICT_W, W, math_text

TEXT = {".md", ".txt", ".tex", ".bib", ".csv", ".tsv", ".rst", ".json", ".yaml", ".yml", ".xml"}
LIMIT = 8 * 1024 * 1024


def _word_lines(data):
    with ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > LIMIT:
            raise ValueError("document text exceeds preview limit")
        xml = archive.read(info)
    if b"<!DOCTYPE" in xml.upper():
        raise ValueError("unexpected XML document type")
    doc = ElementTree.fromstring(xml)
    ns = STRICT_W if doc.tag.startswith(STRICT_W) else W
    body = doc.find(ns + "body")
    if body is None:
        raise ValueError("missing document body")
    lines = []
    for p in body.iter(ns + "p"):
        value = []
        todo = list(reversed(p))
        while todo:
            child = todo.pop()
            if child.tag in {ns + "p", ns + "del", ns + "moveFrom"}:
                continue
            if child.tag in MATH_ROOTS:
                value.append(f"⟦公式: {math_text(child)}⟧")
            elif child.tag == ns + "t":
                value.append(child.text or "")
            elif child.tag == ns + "tab":
                value.append("\t")
            elif child.tag in (ns + "br", ns + "cr"):
                value.append("\n")
            else:
                todo.extend(reversed(child))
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


def diff_details(name, old, new, before, after, display_name=None, *, chinese=False):
    suffix = Path(name).suffix.lower()
    if suffix not in TEXT | {".docx"}:
        yield "二进制文件已变更，不展示正文差异。" if chinese else "   Binary file: content differs; no text preview."
        return
    label = name if display_name is None else display_name
    try:
        lines = unified_diff(_lines(old, suffix), _lines(new, suffix),
                             fromfile=f"{before}/{label}", tofile=f"{after}/{label}", lineterm="")
        line = next(lines, None)
        if line is None:
            yield ("主文档文字未变；排版、图片或其他内容可能有改动。" if chinese
                   else "   Main text unchanged; formatting, media, markup or other content may differ.")
        else:
            yield line
            yield from lines
    except (ValueError, BadZipFile, KeyError, RuntimeError, NotImplementedError, ElementTree.ParseError):
        yield ("无法生成文本差异；仍保留文件变动记录。" if chinese
               else "   Text preview unavailable; file change is still recorded.")


def describe_changes(project, before="latest", after="work", detail=False, short_labels=False):
    left, right = (before[:12], after[:12]) if short_labels else (before, after)
    for kind, name, old, new in project.changes(before, after, detail):
        yield f"{kind}  {name}"
        if detail:
            yield from diff_details(name, old, new, left, right)


def preflight(project, ref, name, threshold=300):
    if Path(name).suffix.lower() != ".pdf":
        raise HistoryError("Choose a PDF path from the saved version.")
    from .core import inspect_pdf

    with TemporaryDirectory() as temp:
        path = Path(temp) / "snapshot.pdf"
        path.write_bytes(project.read(ref, name))
        return inspect_pdf(path, threshold)
