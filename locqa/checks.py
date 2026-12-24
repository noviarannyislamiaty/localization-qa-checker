"""Individual QA checks. Each segment check returns a list of Issue objects."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Optional

from .config import QAConfig, TermEntry
from .icu import ICUError, icu_arguments, placeholder_signature

SEVERITY_RANK = {"info": 0, "warning": 1, "error": 2}

CHECK_NAMES = [
    "missing_key", "extra_key", "empty_target", "placeholder", "markup", "plural",
    "glossary", "dnt", "length", "number_format", "date_format", "whitespace",
    "punctuation", "untranslated", "inconsistent", "llm_review",
]


@dataclass
class Issue:
    lang: str
    key: str
    check: str
    severity: str
    message: str
    source: str = ""
    target: str = ""
    suggestion: Optional[str] = None
    autofix: bool = False
    file: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- helpers
TAG_RE = re.compile(r"<\s*(/?)\s*([A-Za-z][\w-]*)([^<>]*?)(/?)\s*>")
END_PUNCT = ".!?:…"


def strip_markup(text: str) -> str:
    return TAG_RE.sub("", text)


def visible_length(text: str) -> int:
    return len(strip_markup(text))


def tags(text: str) -> List[tuple]:
    out = []
    for m in TAG_RE.finditer(text):
        closing, name, _, selfclose = m.group(1), m.group(2).lower(), m.group(3), m.group(4)
        kind = "close" if closing else ("self" if selfclose or name in ("br", "img") else "open")
        out.append((name, kind))
    return out


def tags_balanced(text: str) -> bool:
    stack = []
    for name, kind in tags(text):
        if kind == "open":
            stack.append(name)
        elif kind == "close":
            if not stack or stack.pop() != name:
                return False
    return not stack


def _last_char(text: str) -> str:
    t = text.rstrip()
    return t[-1] if t else ""


# --------------------------------------------------------------------------- fix functions
def fix_whitespace(src: str, tgt: str, lang: str, cfg: QAConfig) -> str:
    lead = src[: len(src) - len(src.lstrip())]
    trail = src[len(src.rstrip()):]
    core = tgt.strip()
    if "  " not in src:
        core = re.sub(r"(?<=\S) {2,}(?=\S)", " ", core)
    return lead + core + trail


def fix_punctuation(src: str, tgt: str, lang: str, cfg: QAConfig) -> str:
    out = tgt
    s_end, t_end = _last_char(src), _last_char(tgt)
    trail = tgt[len(tgt.rstrip()):]
    body = tgt.rstrip()
    if s_end in END_PUNCT and t_end != s_end:
        if t_end in END_PUNCT:
            body = body[:-1].rstrip("\u202f\u00a0 ")
        if lang == "fr" and cfg.french_punctuation_spacing and s_end in "?!:":
            body = body + "\u202f" + s_end
        else:
            body = body + s_end
        out = body + trail
    elif s_end not in END_PUNCT and t_end in ".!" and t_end != s_end:
        out = body[:-1].rstrip("\u202f\u00a0 ") + trail
    if lang == "fr" and cfg.french_punctuation_spacing:
        out = re.sub(r"(?<=[^\s\u202f\u00a0\d/])([?!;])", "\u202f\\1", out)
        out = re.sub(r"(?<=[^\s\u202f\u00a0\d/:])(:)(?=\s|$)", "\u202f\\1", out)
    if lang == "es" and _last_char(out) == "?" and "¿" not in out:
        lead = len(out) - len(out.lstrip())
        out = out[:lead] + "¿" + out[lead:]
    return out


def format_number(value: float, decimals: int, lang: str, cfg: QAConfig) -> str:
    thousands, dec = cfg.number_formats.get(lang, (",", "."))
    s = f"{value:,.{decimals}f}"
    int_part, _, frac = s.partition(".")
    int_part = int_part.replace(",", thousands[0])
    return int_part + (dec + frac if decimals else "")


EN_NUM_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?![\d])")
ANY_NUM_RE = re.compile(r"\d(?:[\d.,\u00a0\u202f]|(?<=\d) (?=\d{3}\b))*\d|\d")
DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def _source_numbers(src: str):
    for m in EN_NUM_RE.finditer(src):
        tok = m.group(1)
        dec = len(tok.split(".")[1]) if "." in tok else 0
        yield tok, float(tok.replace(",", "")), dec


def _parse_locale_number(tok: str, lang: str, cfg: QAConfig) -> Optional[float]:
    thousands, dec = cfg.number_formats.get(lang, (",", "."))
    t = tok
    for ch in thousands:
        t = t.replace(ch, "")
    t = t.replace(dec, ".")
    try:
        return float(t)
    except ValueError:
        return None


def fix_number(src: str, tgt: str, lang: str, cfg: QAConfig) -> str:
    out = tgt
    for tok, val, dec in _source_numbers(src):
        if tok in out:
            out = out.replace(tok, format_number(val, dec, lang, cfg))
    return out


def _date_parts(m, order: str):
    a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return (y, a, b) if order == "MDY" else (y, b, a)


def _format_date(y: int, mth: int, d: int, order: str) -> str:
    return f"{mth:02d}/{d:02d}/{y}" if order == "MDY" else f"{d:02d}/{mth:02d}/{y}"


def fix_date(src: str, tgt: str, lang: str, cfg: QAConfig) -> str:
    s_order = cfg.date_order.get(cfg.source_lang, "MDY")
    t_order = cfg.date_order.get(lang, "DMY")
    out = tgt
    for m in DATE_RE.finditer(src):
        y, mth, d = _date_parts(m, s_order)
        if m.group(0) in out and s_order != t_order:
            out = out.replace(m.group(0), _format_date(y, mth, d, t_order))
    return out


FIXERS: Dict[str, Callable[[str, str, str, QAConfig], str]] = {
    "whitespace": fix_whitespace,
    "punctuation": fix_punctuation,
    "number_format": fix_number,
    "date_format": fix_date,
}


# --------------------------------------------------------------------------- segment checks
def check_placeholders(key, src, tgt, lang, cfg) -> List[Issue]:
    s_names, s_pf, _ = placeholder_signature(src)
    t_names, t_pf, t_valid = placeholder_signature(tgt)
    probs = []
    missing = sorted(s_names - t_names)
    extra = sorted(t_names - s_names)
    if missing:
        probs.append("missing {" + "}, {".join(missing) + "}")
    if extra:
        probs.append("unexpected {" + "}, {".join(extra) + "}")
    if s_pf != t_pf:
        probs.append(f"printf tokens differ (source {dict(s_pf)} vs target {dict(t_pf)})")
    if not t_valid and placeholder_signature(src)[2]:
        probs.append("unbalanced ICU braces in target")
    if probs:
        return [Issue(lang, key, "placeholder", "error", "Placeholder mismatch: " + "; ".join(probs), src, tgt)]
    return []


def check_markup(key, src, tgt, lang, cfg) -> List[Issue]:
    s_tags, t_tags = Counter(tags(src)), Counter(tags(tgt))
    if not s_tags and not t_tags:
        return []
    probs = []
    if s_tags != t_tags:
        miss = s_tags - t_tags
        extra = t_tags - s_tags
        if miss:
            probs.append("missing " + ", ".join(f"<{'/' if k == 'close' else ''}{n}>" for n, k in miss))
        if extra:
            probs.append("extra " + ", ".join(f"<{'/' if k == 'close' else ''}{n}>" for n, k in extra))
    if not tags_balanced(tgt):
        probs.append("tags not properly nested/closed")
    if probs:
        return [Issue(lang, key, "markup", "error", "Markup mismatch: " + "; ".join(probs), src, tgt)]
    return []


def check_plural(key, src, tgt, lang, cfg) -> List[Issue]:
    try:
        _, s_pl = icu_arguments(src)
    except ICUError:
        return []
    if not s_pl:
        return []
    try:
        _, t_pl = icu_arguments(tgt)
    except ICUError:
        return [Issue(lang, key, "plural", "error", "Target plural is not valid ICU syntax", src, tgt)]
    if not t_pl:
        return [Issue(lang, key, "plural", "error", "Source is an ICU plural but target is not", src, tgt)]
    required, allowed = cfg.plural_rules.get(lang, (["other"], ["zero", "one", "two", "few", "many", "other"]))
    probs = []
    s_vars = [v for v, _ in s_pl]
    t_vars = [v for v, _ in t_pl]
    if sorted(s_vars) != sorted(t_vars):
        probs.append(f"plural variable(s) {t_vars} differ from source {s_vars}")
    for var, branches in t_pl:
        cats = {c for c in branches if not c.startswith("=")}
        miss = [c for c in required if c not in cats]
        bad = sorted(c for c in cats if c not in allowed)
        if miss:
            probs.append(f"'{var}' missing required categories {miss} for {lang}")
        if bad:
            probs.append(f"'{var}' has categories {bad} not used in {lang}")
    if probs:
        return [Issue(lang, key, "plural", "error", "Plural problem: " + "; ".join(probs), src, tgt)]
    return []


def check_dnt(key, src, tgt, lang, cfg) -> List[Issue]:
    probs = []
    for brand in sorted(cfg.brands, key=len, reverse=True):
        pat = r"(?<!\w)" + re.escape(brand) + r"(?!\w)"
        n_src = len(re.findall(pat, src))
        if n_src and len(re.findall(pat, tgt)) < n_src:
            probs.append(f"'{brand}' must stay untranslated and keep its exact spelling")
    if probs:
        return [Issue(lang, key, "dnt", "error", "Do-not-translate term altered: " + "; ".join(probs), src, tgt)]
    return []


def check_glossary(key, src, tgt, lang, cfg, termbase: List[TermEntry]) -> List[Issue]:
    issues = []
    for t in termbase:
        if t.lang != lang:
            continue
        if not re.search(r"(?<!\w)" + re.escape(t.source) + r"\w*", src, re.I):
            continue
        for f in t.forbidden:
            if re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", tgt, re.I):
                sugg = re.sub(r"(?<!\w)" + re.escape(f) + r"(?!\w)",
                              lambda m: t.target.capitalize() if m.group(0)[0].isupper() else t.target,
                              tgt, flags=re.I)
                issues.append(Issue(lang, key, "glossary", "error",
                                    f"Forbidden term '{f}' used for '{t.source}'; use '{t.target}'",
                                    src, tgt, suggestion=sugg))
                break
        else:
            if t.target.lower() not in tgt.lower():
                issues.append(Issue(lang, key, "glossary", "warning",
                                    f"Approved term '{t.target}' for '{t.source}' not found", src, tgt))
    return issues


def check_length(key, src, tgt, lang, cfg) -> List[Issue]:
    tl, sl = visible_length(tgt), visible_length(src)
    limit = cfg.ui_limits.get(key)
    if limit is not None and tl > limit:
        return [Issue(lang, key, "length", "error",
                      f"UI limit exceeded: {tl} chars > max {limit}", src, tgt)]
    if limit is None and sl >= cfg.expansion_min_source_len and tl > cfg.max_expansion_ratio * sl:
        return [Issue(lang, key, "length", "warning",
                      f"Text expansion {tl / sl:.0%} of source exceeds {cfg.max_expansion_ratio:.0%}", src, tgt)]
    return []


def check_numbers(key, src, tgt, lang, cfg) -> List[Issue]:
    issues = []
    t_vals = [_parse_locale_number(m.group(0), lang, cfg) for m in ANY_NUM_RE.finditer(tgt)]
    for tok, val, dec in _source_numbers(src):
        expected = format_number(val, dec, lang, cfg)
        if tok in tgt and tok != expected:
            issues.append(Issue(lang, key, "number_format", "warning",
                                f"Number '{tok}' uses source-locale format; expected '{expected}'",
                                src, tgt, suggestion=fix_number(src, tgt, lang, cfg), autofix=True))
        elif not any(v is not None and abs(v - val) < 1e-9 for v in t_vals):
            issues.append(Issue(lang, key, "number_format", "warning",
                                f"Number {tok} from source not found in target (expected '{expected}')", src, tgt))
    return issues[:1]


def check_dates(key, src, tgt, lang, cfg) -> List[Issue]:
    s_order = cfg.date_order.get(cfg.source_lang, "MDY")
    t_order = cfg.date_order.get(lang, "DMY")
    for m in DATE_RE.finditer(src):
        y, mth, d = _date_parts(m, s_order)
        expected = _format_date(y, mth, d, t_order)
        found = [_date_parts(tm, t_order) for tm in DATE_RE.finditer(tgt)]
        if (y, mth, d) in found:
            continue
        if m.group(0) in tgt and s_order != t_order:
            return [Issue(lang, key, "date_format", "warning",
                          f"Date '{m.group(0)}' kept in {s_order} order; expected '{expected}' ({t_order})",
                          src, tgt, suggestion=fix_date(src, tgt, lang, cfg), autofix=True)]
        return [Issue(lang, key, "date_format", "warning",
                      f"Date {m.group(0)} from source not found in target (expected '{expected}')", src, tgt)]
    return []


def check_whitespace(key, src, tgt, lang, cfg) -> List[Issue]:
    probs = []
    if (src[:1].isspace()) != (tgt[:1].isspace()):
        probs.append("leading whitespace differs")
    if (src[-1:].isspace()) != (tgt[-1:].isspace()):
        probs.append("trailing whitespace differs")
    if re.search(r"\S {2,}\S", tgt) and not re.search(r"\S {2,}\S", src):
        probs.append("double space in target")
    if probs:
        return [Issue(lang, key, "whitespace", "info", "Whitespace: " + "; ".join(probs), src, tgt,
                      suggestion=fix_whitespace(src, tgt, lang, cfg), autofix=True)]
    return []


def check_punctuation(key, src, tgt, lang, cfg) -> List[Issue]:
    probs = []
    s_end, t_end = _last_char(src), _last_char(tgt)
    if s_end != "}" and (s_end in END_PUNCT or t_end in END_PUNCT) and s_end != t_end:
        probs.append(f"ending punctuation '{s_end}' vs '{t_end}'")
    if lang == "fr" and cfg.french_punctuation_spacing:
        if re.search(r"[^\s\u202f\u00a0\d/][?!;]", tgt) or re.search(r"[^\s\u202f\u00a0\d/:]:(\s|$)", tgt):
            probs.append("French requires a (narrow) non-breaking space before ? ! : ;")
    if lang == "es" and t_end == "?" and "¿" not in tgt:
        probs.append("Spanish question missing opening '¿'")
    if probs:
        return [Issue(lang, key, "punctuation", "info", "Punctuation: " + "; ".join(probs), src, tgt,
                      suggestion=fix_punctuation(src, tgt, lang, cfg), autofix=True)]
    return []


def _is_trivially_untranslatable(src: str, cfg: QAConfig) -> bool:
    t = src
    for b in cfg.brands:
        t = t.replace(b, " ")
    t = strip_markup(t)
    t = re.sub(r"\{[^{}]*\}|%(?:\d+\$)?[sd@]", " ", t)
    return not re.search(r"[A-Za-z]{3,}", t)


def check_untranslated(key, src, tgt, lang, cfg) -> List[Issue]:
    if tgt.strip() == src.strip() and src.strip() and src.strip() not in cfg.allow_untranslated \
            and not _is_trivially_untranslatable(src, cfg):
        return [Issue(lang, key, "untranslated", "warning", "Target is identical to source (untranslated?)",
                      src, tgt)]
    return []


SEGMENT_CHECKS = [check_placeholders, check_markup, check_plural, check_dnt, check_length,
                  check_numbers, check_dates, check_whitespace, check_punctuation, check_untranslated]


# --------------------------------------------------------------------------- catalog checks
def check_keys(source: Dict[str, str], target: Dict[str, str], lang: str) -> List[Issue]:
    issues = []
    for k, v in source.items():
        if k not in target:
            issues.append(Issue(lang, k, "missing_key", "error", "Key missing in target file", v, ""))
        elif not target[k].strip() and v.strip():
            issues.append(Issue(lang, k, "empty_target", "error", "Target is empty", v, target[k]))
    for k, v in target.items():
        if k not in source:
            issues.append(Issue(lang, k, "extra_key", "warning", "Key not present in source (obsolete?)", "", v))
    return issues


def check_inconsistent(source: Dict[str, str], target: Dict[str, str], lang: str) -> List[Issue]:
    groups: Dict[str, List[str]] = defaultdict(list)
    for k, v in source.items():
        if k in target and v.strip():
            groups[v.strip()].append(k)
    issues = []
    for src_text, keys in groups.items():
        if len(keys) < 2:
            continue
        variants = Counter(target[k].strip() for k in keys)
        if len(variants) < 2:
            continue
        top_count = variants.most_common(1)[0][1]
        majority = next(target[k].strip() for k in keys if variants[target[k].strip()] == top_count)
        for k in keys:
            if target[k].strip() != majority:
                issues.append(Issue(lang, k, "inconsistent", "warning",
                                    f"'{src_text}' translated as '{target[k].strip()}' here but "
                                    f"'{majority}' elsewhere ({', '.join(keys)})",
                                    source[k], target[k], suggestion=majority))
    return issues
