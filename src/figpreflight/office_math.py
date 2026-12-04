"""Readable, structural previews of native Office Math (not a layout renderer)."""

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
STRICT_M = "{http://purl.oclc.org/ooxml/officeDocument/math}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
STRICT_W = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
MATH_ROOTS = {ns + local for ns in (M, STRICT_M) for local in ("oMath", "oMathPara")}
PROPERTIES = {"chr", "begChr", "endChr", "sepChr", "degHide", "subHide", "supHide"}


def _matches(node, namespace, local):
    return node.tag == namespace + local


def _prop(node, ns, name, default=""):
    for group in node:
        if group.tag.startswith(ns) and group.tag.endswith("Pr"):
            for setting in group:
                if _matches(setting, ns, name):
                    return setting.get(ns + "val", "1")
    return default


def _hidden(node, ns, name):
    return _prop(node, ns, name).lower() in {"1", "on", "true"}


def math_text(node, depth=0):
    if depth > 100:
        raise ValueError("Office Math nesting exceeds preview limit")
    ns = STRICT_M if node.tag.startswith(STRICT_M) else M
    tag = node.tag.removeprefix(ns)
    if tag in {"t", W + "t", STRICT_W + "t"}:
        return node.text or ""
    if tag.endswith("Pr") or tag in {W + "del", STRICT_W + "del", W + "moveFrom", STRICT_W + "moveFrom"}:
        return ""

    def child(local):
        item = node.find(ns + local)
        return math_text(item, depth + 1) if item is not None else ""

    if tag == "f":
        return f"({child('num')})/({child('den')})"
    if tag in {"sSub", "sSup", "sSubSup", "sPre"}:
        stem = f"({child('e')})"
        sub = f"_({child('sub')})" if tag != "sSup" else ""
        sup = f"^({child('sup')})" if tag != "sSub" else ""
        return sub + sup + stem if tag == "sPre" else stem + sub + sup
    if tag == "rad":
        degree = "" if _hidden(node, ns, "degHide") else child("deg")
        return f"root[{degree}]({child('e')})" if degree else f"√({child('e')})"
    if tag == "nary":
        operator = _prop(node, ns, "chr", "∫")
        sub = "" if _hidden(node, ns, "subHide") else child("sub")
        sup = "" if _hidden(node, ns, "supHide") else child("sup")
        return f"{operator}" + (f"_({sub})" if sub else "") + (f"^({sup})" if sup else "") + f"({child('e')})"
    if tag == "d":
        sep = _prop(node, ns, "sepChr", "|")
        parts = [math_text(item, depth + 1) for item in node if _matches(item, ns, "e")]
        return _prop(node, ns, "begChr", "(") + sep.join(parts) + _prop(node, ns, "endChr", ")")

    parts = [math_text(item, depth + 1) for item in node if not item.tag.endswith("Pr")]
    if tag in {"oMath", "r", "e", "deg", "num", "den", "sub", "sup", "lim"} or not node.tag.startswith(ns):
        return "".join(parts)
    if tag == "oMathPara":
        return " ; ".join(part for part in parts if part)
    if tag in {"m", "mr", "eqArr"}:
        separator = " ; " if tag != "mr" else ", "
        return f"[{separator.join(parts)}]"
    # Preserve otherwise unsupported construct names and meaningful symbols in linear form.
    props = ", ".join(f"{key}={value}" for key in sorted(PROPERTIES)
                      if (value := _prop(node, ns, key)))
    signature = f"[{props}]" if props else ""
    return f"{tag}{signature}({', '.join(part for part in parts if part)})"
