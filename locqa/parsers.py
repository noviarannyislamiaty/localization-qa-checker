"""Readers and writers for common mobile/web string-file formats.

Supported formats (detected by file extension):

* ``.json``    flat or nested JSON objects (nested keys are flattened with ``.``)
* ``.po``      gettext PO files (simple parser: msgctxt/msgid/msgstr, multi-line strings)
* ``.xml``     Android ``strings.xml`` (``<string>`` and ``<plurals>`` elements)
* ``.strings`` iOS / macOS ``Localizable.strings``

Every reader returns an ordered ``dict[str, str]`` mapping key -> text.
For PO files the key is ``msgctxt`` when present, otherwise ``msgid``.
Android ``<plurals>`` are converted to an ICU plural string so that the
same checks apply to every format.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict

Catalog = Dict[str, str]


class ParseError(ValueError):
    """Raised when a string file cannot be parsed."""


# --------------------------------------------------------------------------- JSON
def _flatten(obj, prefix: str, out: Catalog) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(obj, str):
        out[prefix] = obj
    elif obj is None:
        out[prefix] = ""
    else:
        raise ParseError(f"Unsupported JSON value for key '{prefix}': {type(obj).__name__}")


def parse_json(text: str) -> Catalog:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ParseError("Top-level JSON value must be an object")
    out: Catalog = {}
    _flatten(data, "", out)
    return out


def write_json(cat: Catalog) -> str:
    return json.dumps(cat, ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------------------------- PO
_PO_ESC = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def _po_unquote(s: str) -> str:
    s = s.strip()
    if not (s.startswith('"') and s.endswith('"')) or len(s) < 2:
        raise ParseError(f"Malformed PO string: {s!r}")
    body = s[1:-1]
    return re.sub(r'\\(.)', lambda m: _PO_ESC.get(m.group(1), m.group(1)), body)


def _po_quote(s: str) -> str:
    s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{s}"'


def parse_po(text: str, use_source_as_key: bool = False) -> Catalog:
    """Parse a PO file. Key = msgctxt if present else msgid.

    The header entry (empty msgid) is skipped. Fuzzy entries are kept.
    """
    entries = []
    cur: dict = {}
    field = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if not line and cur:
                entries.append(cur)
                cur, field = {}, None
            continue
        m = re.match(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(".*")$', line)
        if m:
            field = m.group(1)
            if field == "msgid" and "msgid" in cur:
                entries.append(cur)
                cur = {}
            if field == "msgctxt" and ("msgid" in cur):
                entries.append(cur)
                cur = {}
            cur[field] = _po_unquote(m.group(2))
        elif line.startswith('"') and field:
            cur[field] += _po_unquote(line)
        else:
            raise ParseError(f"Unexpected PO line: {raw!r}")
    if cur:
        entries.append(cur)
    out: Catalog = {}
    for e in entries:
        if "msgid" not in e:
            raise ParseError("PO entry without msgid")
        if e["msgid"] == "" and "msgctxt" not in e:
            continue  # header
        key = e.get("msgctxt") or e["msgid"]
        if use_source_as_key:
            out[key] = e["msgid"]
        else:
            out[key] = e.get("msgstr", e.get("msgstr[0]", ""))
    return out


def write_po(target: Catalog, source: Catalog, lang: str) -> str:
    lines = [
        'msgid ""',
        'msgstr ""',
        _po_quote(f"Language: {lang}\n"),
        _po_quote("Content-Type: text/plain; charset=UTF-8\n"),
        "",
    ]
    for key, tgt in target.items():
        lines.append(f"msgctxt {_po_quote(key)}")
        lines.append(f"msgid {_po_quote(source.get(key, ''))}")
        lines.append(f"msgstr {_po_quote(tgt)}")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- Android XML
def _android_unescape(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    _esc = {"'": "'", '"': '"', "n": "\n", "@": "@", "?": "?", "\\": "\\", "t": "\t"}
    return re.sub(r"\\(.)", lambda m: _esc.get(m.group(1), "\\" + m.group(1)), s)


def _android_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace("\n", "\\n")


def _inner_xml(el: ET.Element) -> str:
    """Return the inner content of an element including child markup (e.g. <b>)."""
    parts = [el.text or ""]
    for child in el:
        parts.append(ET.tostring(child, encoding="unicode"))
    return "".join(parts)


def parse_android_xml(text: str) -> Catalog:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ParseError(f"Invalid Android XML: {exc}") from exc
    if root.tag != "resources":
        raise ParseError("Android strings file must have a <resources> root")
    out: Catalog = {}
    for el in root:
        name = el.get("name")
        if not name:
            continue
        if el.tag == "string":
            out[name] = _android_unescape(_inner_xml(el))
        elif el.tag == "plurals":
            branches = []
            for item in el.findall("item"):
                q = item.get("quantity", "other")
                branches.append(f"{q} {{{_android_unescape(_inner_xml(item))}}}")
            out[name] = "{count, plural, " + " ".join(branches) + "}"
    return out


def write_android_xml(cat: Catalog) -> str:
    from .icu import parse_plural  # local import to avoid cycle

    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
    for key, val in cat.items():
        plural = parse_plural(val)
        if plural is not None and plural[0] == "count" and val.strip().startswith("{count, plural,") \
                and val.strip().endswith("}") and plural[2] == "":
            lines.append(f'    <plurals name="{key}">')
            for cat_name, branch in plural[1].items():
                body = _android_escape(branch)
                if "<" in body or "&" in body:
                    body = f"<![CDATA[{body}]]>"
                lines.append(f'        <item quantity="{cat_name}">{body}</item>')
            lines.append("    </plurals>")
        else:
            body = _android_escape(val)
            if body != body.strip() or "  " in body:
                body = f'"{body}"'
            if "<" in body or "&" in body:
                body = f"<![CDATA[{body}]]>"
            lines.append(f'    <string name="{key}">{body}</string>')
    lines.append("</resources>")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- iOS .strings
_STRINGS_RE = re.compile(r'"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;')
_IOS_ESC = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def _ios_unescape(s: str) -> str:
    return re.sub(r'\\(.)', lambda m: _IOS_ESC.get(m.group(1), m.group(1)), s)


def _ios_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def parse_ios_strings(text: str) -> Catalog:
    # strip /* */ and // comments that are outside quoted strings
    cleaned = re.sub(r'/\*.*?\*/', "", text, flags=re.S)
    cleaned = "\n".join(l for l in cleaned.splitlines() if not l.strip().startswith("//"))
    out: Catalog = {}
    pos = 0
    for m in _STRINGS_RE.finditer(cleaned):
        gap = cleaned[pos:m.start()].strip()
        if gap:
            raise ParseError(f"Unexpected content in .strings file: {gap[:40]!r}")
        out[_ios_unescape(m.group(1))] = _ios_unescape(m.group(2))
        pos = m.end()
    if cleaned[pos:].strip():
        raise ParseError(f"Unexpected trailing content in .strings file: {cleaned[pos:].strip()[:40]!r}")
    return out


def write_ios_strings(cat: Catalog) -> str:
    return "".join(f'"{_ios_escape(k)}" = "{_ios_escape(v)}";\n' for k, v in cat.items())


# --------------------------------------------------------------------------- dispatch
FORMATS = {".json": "json", ".po": "po", ".xml": "android", ".strings": "ios"}


def detect_format(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext not in FORMATS:
        raise ParseError(f"Unsupported file extension: {ext or '(none)'}")
    return FORMATS[ext]


def load_catalog(path: str | Path) -> Catalog:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    fmt = detect_format(p)
    if fmt == "json":
        return parse_json(text)
    if fmt == "po":
        return parse_po(text)
    if fmt == "android":
        return parse_android_xml(text)
    return parse_ios_strings(text)


def dump_catalog(cat: Catalog, path: str | Path, source: Catalog | None = None, lang: str = "") -> None:
    p = Path(path)
    fmt = detect_format(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        text = write_json(cat)
    elif fmt == "po":
        text = write_po(cat, source or {}, lang)
    elif fmt == "android":
        text = write_android_xml(cat)
    else:
        text = write_ios_strings(cat)
    p.write_text(text, encoding="utf-8")
