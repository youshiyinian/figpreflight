"""Create local, human-readable reports between two saved manuscript revisions."""
from itertools import islice
from pathlib import Path
import re
import unicodedata

from .history import HistoryError
from .paper import diff_details

GROUPS = (("A", "新增"), ("M", "修改"), ("D", "删除"))
MAX_DIFF_LINES = 500


def _visible_name(name):
    return "".join(
        f"\\u{ord(c):04x}" if unicodedata.category(c) in {"Cc", "Cf", "Zl", "Zp"} else c
        for c in name
    )


def _fence(text):
    length = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * (length + 1)


def _inline(value):
    value = _visible_name(value)
    fence = _fence(value)
    return f"{fence} {value} {fence}"


def _header(out, older, newer, groups, include_text):
    count = "，".join(f"{label} {len(groups[kind])} 项" for kind, label in GROUPS)
    out.write("# 论文修订报告\n\n")
    for label, version in (("旧版本", older), ("新版本", newer)):
        out.write(f"- {label}：{_inline(version['id'])}（{version['date']}）\n")
    out.write(f"\n{count}。\n\n")
    if not include_text:
        out.write("仅列出文件变动，不包含稿件正文或版本备注。共享前请检查文件名。\n")
    else:
        out.write("报告含稿件正文片段。共享前请检查内容。Word 比较主文档段落文字和原生公式的线性预览，不比较排版、批注或图片。\n")
    for kind, label in GROUPS:
        if groups[kind]:
            out.write(f"\n## {label}\n\n")
            for name in groups[kind]:
                out.write(f"- {_inline(name)}\n")


def export_report(project, before, after, destination, include_text=False):
    """Write a new UTF-8 .md file; revisions are resolved before reading any contents."""
    path = Path(destination).resolve()
    if path.suffix.lower() != ".md":
        raise HistoryError("Choose a destination ending in .md.")
    if path.is_relative_to(project.root):
        raise HistoryError("Export the report outside the manuscript project.")
    # Do not follow a file symlink when deciding whether an output already exists.
    output = Path(destination).absolute()
    older, newer = project.revision_info(before, after)
    if older["id"] == newer["id"]:
        raise HistoryError("Choose two different saved versions.")
    left, right = older["id"], newer["id"]
    groups = {kind: [] for kind, _ in GROUPS}
    for kind, name, _, _ in project.changes(left, right):
        groups[kind].append(name)
    handle = output.open("x", encoding="utf-8", newline="\n")
    try:
        with handle as out:
            _header(out, older, newer, groups, include_text)
            if include_text and any(groups.values()):
                out.write("\n## 正文差异\n")
                for _, name, old, new in project.changes(left, right, detail=True):
                    display = _visible_name(name)
                    title = _inline(name)
                    details = list(islice(diff_details(name, old, new, left[:12], right[:12],
                                                        display, chinese=True), MAX_DIFF_LINES + 1))
                    out.write(f"\n### {title}\n\n")
                    if details and details[0].startswith("--- "):
                        block = "\n".join(details[:MAX_DIFF_LINES])
                        fence = max("```", _fence(block), key=len)
                        out.write(f"{fence}diff\n{block}\n{fence}\n")
                        if len(details) > MAX_DIFF_LINES:
                            out.write(f"\n该文件只显示前 {MAX_DIFF_LINES} 行差异。\n")
                    else:
                        out.write("\n".join(line.strip() for line in details) + "\n")
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return output
