"""Precision / recall of detected issues against an injected-defect ground truth.

Matching is strict: a detection is a true positive only if (bundle, lang, key, check)
equals a ground-truth entry. Any other detection counts as a false positive,
including legitimate side effects of an injected defect flagged under another check.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Tuple


def _prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def evaluate(detected: Iterable[Tuple[str, str, str, str]], truth: Iterable[Tuple[str, str, str, str]]):
    """Both inputs: iterables of (bundle, lang, key, check). Returns (overall, per_check, fp_list, fn_list)."""
    det = set(detected)
    gt = set(truth)
    tp_set = det & gt
    fp_set = det - gt
    fn_set = gt - det
    overall = _prf(len(tp_set), len(fp_set), len(fn_set))
    per: Dict[str, Dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for s, name in ((tp_set, "tp"), (fp_set, "fp"), (fn_set, "fn")):
        for item in s:
            per[item[3]][name] += 1
    per_check = {c: _prf(v["tp"], v["fp"], v["fn"]) for c, v in sorted(per.items())}
    return overall, per_check, sorted(fp_set), sorted(fn_set)


def by_language(detected, truth) -> Dict[str, Dict[str, float]]:
    langs = sorted({d[1] for d in detected} | {t[1] for t in truth})
    out = {}
    for lang in langs:
        o, _, _, _ = evaluate([d for d in detected if d[1] == lang], [t for t in truth if t[1] == lang])
        out[lang] = o
    return out
