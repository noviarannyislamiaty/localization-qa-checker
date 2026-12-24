"""Tiny ICU MessageFormat / printf placeholder extraction (no external deps)."""
from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

PRINTF_RE = re.compile(r"%(?:(\d+)\$)?[-+ 0#]*\d*(?:\.\d+)?([sdifuxXeEgGc@])")
PLURAL_KINDS = ("plural", "select", "selectordinal")


class ICUError(ValueError):
    pass


def _split_top_level(text: str) -> List[Tuple[str, str]]:
    """Split text into ('text', s) and ('arg', inner) chunks at brace depth 0.

    Raises ICUError on unbalanced braces.
    """
    chunks: List[Tuple[str, str]] = []
    depth = 0
    buf = []
    start = 0
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                if buf:
                    chunks.append(("text", "".join(buf)))
                    buf = []
                start = i + 1
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                raise ICUError("Unbalanced '}'")
            if depth == 0:
                chunks.append(("arg", text[start:i]))
        elif depth == 0:
            buf.append(ch)
    if depth != 0:
        raise ICUError("Unbalanced '{'")
    if buf:
        chunks.append(("text", "".join(buf)))
    return chunks


def _parse_branches(body: str) -> Dict[str, str]:
    """Parse 'one {# file} other {# files}' into {'one': '# file', ...}."""
    branches: Dict[str, str] = {}
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i].isspace():
            i += 1
        if i >= n:
            break
        m = re.match(r"(=?\w+)\s*\{", body[i:])
        if not m:
            raise ICUError(f"Bad plural branch near: {body[i:i+20]!r}")
        name = m.group(1)
        j = i + m.end()  # position after '{'
        depth = 1
        k = j
        while k < n and depth:
            if body[k] == "{":
                depth += 1
            elif body[k] == "}":
                depth -= 1
            k += 1
        if depth:
            raise ICUError("Unbalanced plural branch")
        branches[name] = body[j:k - 1]
        i = k
    return branches


def parse_plural(text: str) -> Optional[Tuple[str, Dict[str, str], str]]:
    """Return (variable, branches, text_outside) for the first top-level plural/select.

    Returns None if there is none or the text is not valid ICU.
    """
    try:
        chunks = _split_top_level(text)
    except ICUError:
        return None
    outside = []
    found = None
    for kind, s in chunks:
        if kind == "arg" and found is None:
            parts = [p.strip() for p in s.split(",", 2)]
            if len(parts) == 3 and parts[1] in PLURAL_KINDS:
                try:
                    found = (parts[0], _parse_branches(parts[2]))
                except ICUError:
                    return None
                continue
            outside.append("{" + s + "}")
        else:
            outside.append(s if kind == "text" else "{" + s + "}")
    if found is None:
        return None
    return found[0], found[1], "".join(outside).strip()


def icu_arguments(text: str) -> Tuple[set, List[Tuple[str, Dict[str, str]]]]:
    """Return (set of argument names, list of plural structures). Raises ICUError."""
    names: set = set()
    plurals: List[Tuple[str, Dict[str, str]]] = []
    for kind, s in _split_top_level(text):
        if kind != "arg":
            continue
        parts = [p.strip() for p in s.split(",", 2)]
        name = parts[0]
        if not re.fullmatch(r"[A-Za-z_][\w]*|\d+", name):
            continue  # literal braces, not an argument
        names.add(name)
        if len(parts) == 3 and parts[1] in PLURAL_KINDS:
            branches = _parse_branches(parts[2])
            plurals.append((name, branches))
            for b in branches.values():
                sub_names, sub_plurals = icu_arguments(b)
                names |= sub_names
                plurals.extend(sub_plurals)
    return names, plurals


def printf_tokens(text: str) -> Counter:
    """Counter of normalised printf tokens. '%%' is ignored. Positional %1$s -> '1$s'."""
    cleaned = text.replace("%%", "")
    c: Counter = Counter()
    for m in PRINTF_RE.finditer(cleaned):
        pos, conv = m.group(1), m.group(2)
        c[f"{pos}${conv}" if pos else conv] += 1
    return c


def placeholder_signature(text: str) -> Tuple[set, Counter, bool]:
    """(icu names, printf counter, icu_valid)."""
    try:
        names, _ = icu_arguments(text)
        valid = True
    except ICUError:
        names, valid = set(re.findall(r"\{([A-Za-z_]\w*)\}", text)), False
    return names, printf_tokens(text), valid
