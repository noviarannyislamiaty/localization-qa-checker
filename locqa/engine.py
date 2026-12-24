"""QA engine: runs every check over a source catalog and its target catalogs."""
from __future__ import annotations

from typing import Dict, List, Optional

from . import checks as C
from .config import QAConfig, TermEntry
from .llm import ReviewProvider


def _merge(issues: List[C.Issue]) -> List[C.Issue]:
    """One issue per (lang, key, check): keep highest severity, join messages."""
    merged: Dict[tuple, C.Issue] = {}
    for it in issues:
        k = (it.lang, it.key, it.check)
        if k not in merged:
            merged[k] = it
            continue
        cur = merged[k]
        if C.SEVERITY_RANK[it.severity] > C.SEVERITY_RANK[cur.severity]:
            it.message = it.message + " | " + cur.message
            it.suggestion = it.suggestion or cur.suggestion
            merged[k] = it
        else:
            cur.message = cur.message + " | " + it.message
            cur.suggestion = cur.suggestion or it.suggestion
    return list(merged.values())


def run_qa(source: Dict[str, str], targets: Dict[str, Dict[str, str]], cfg: Optional[QAConfig] = None,
           termbase: Optional[List[TermEntry]] = None, reviewer: Optional[ReviewProvider] = None,
           files: Optional[Dict[str, str]] = None) -> List[C.Issue]:
    cfg = cfg or QAConfig()
    termbase = termbase or []
    files = files or {}
    all_issues: List[C.Issue] = []
    for lang, target in targets.items():
        issues = C.check_keys(source, target, lang)
        for key, src in source.items():
            if key not in target or not target[key].strip():
                continue
            tgt = target[key]
            for fn in C.SEGMENT_CHECKS:
                issues.extend(fn(key, src, tgt, lang, cfg))
            issues.extend(C.check_glossary(key, src, tgt, lang, cfg, termbase))
            if reviewer is not None:
                for f in reviewer.review(key, src, tgt, lang):
                    issues.append(C.Issue(lang, key, "llm_review", f.severity,
                                          f"[{reviewer.name}] {f.message}", src, tgt, suggestion=f.suggestion))
        issues.extend(C.check_inconsistent(source, target, lang))
        for it in issues:
            it.file = files.get(lang, "")
        all_issues.extend(_merge(issues))
    order = {k: i for i, k in enumerate(source)}
    all_issues.sort(key=lambda i: (i.lang, -C.SEVERITY_RANK[i.severity], order.get(i.key, 10**6), i.check))
    return all_issues


def apply_autofixes(source: Dict[str, str], target: Dict[str, str], issues: List[C.Issue],
                    lang: str, cfg: Optional[QAConfig] = None) -> Dict[str, str]:
    """Apply only *safe* fixes (whitespace, punctuation, number and date format).

    Fixes are recomputed sequentially on the current text so that several fixes on
    one key compose correctly. Returns a new catalog; the input is not modified.
    """
    cfg = cfg or QAConfig()
    fixed = dict(target)
    by_key: Dict[str, List[str]] = {}
    for it in issues:
        if it.lang == lang and it.autofix and it.check in C.FIXERS:
            by_key.setdefault(it.key, []).append(it.check)
    order = ["whitespace", "number_format", "date_format", "punctuation"]
    for key, checks_ in by_key.items():
        if key not in fixed or key not in source:
            continue
        txt = fixed[key]
        for chk in order:
            if chk in checks_:
                txt = C.FIXERS[chk](source[key], txt, lang, cfg)
        fixed[key] = txt
    return fixed


def exit_code(issues: List[C.Issue], fail_on: str = "error") -> int:
    """CI exit code: 1 if any issue at or above `fail_on` severity, else 0."""
    if fail_on not in C.SEVERITY_RANK:
        raise ValueError(f"fail_on must be one of {list(C.SEVERITY_RANK)}")
    threshold = C.SEVERITY_RANK[fail_on]
    return 1 if any(C.SEVERITY_RANK[i.severity] >= threshold for i in issues) else 0


def summarize(issues: List[C.Issue]) -> Dict[str, Dict[str, int]]:
    """{lang: {check: count}}"""
    out: Dict[str, Dict[str, int]] = {}
    for it in issues:
        out.setdefault(it.lang, {}).setdefault(it.check, 0)
        out[it.lang][it.check] += 1
    return out
