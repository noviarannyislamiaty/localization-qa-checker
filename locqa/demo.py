"""End-to-end demo:  python -m locqa.demo

1. regenerate the seeded sample bundles (JSON/PO/Android XML and iOS .strings) with injected defects
2. run every QA check (+ offline LLM reviewer) on both bundles
3. score detections against the ground truth (precision / recall / F1)
4. write HTML + XLSX reports, charts, auto-fixed files and metrics.json
5. re-run QA on the auto-fixed files and on the clean catalogs (false-positive baseline)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import QAConfig, load_termbase
from .engine import apply_autofixes, exit_code, run_qa, summarize
from .evaluate import by_language, evaluate
from .llm import OfflineReviewer
from .parsers import dump_catalog, load_catalog
from .report import chart_issues_by_type, chart_precision_recall, write_html, write_xlsx
from .sample_data import BUNDLES, generate

ROOT = Path(__file__).resolve().parent.parent


def run(data_dir: Path, out_dir: Path, seed: int = 7, verbose: bool = True) -> dict:
    gen = generate(data_dir, seed)
    cfg = QAConfig.from_yaml(data_dir / "qa_config.yaml")
    termbase = load_termbase(data_dir / "termbase.csv")
    truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))
    reviewer = OfflineReviewer()
    out_dir.mkdir(parents=True, exist_ok=True)

    all_issues, detected, residual_issues = [], [], []
    per_bundle = {}
    for bundle, spec in BUNDLES.items():
        source = load_catalog(data_dir / bundle / spec["source"])
        targets = {lang: load_catalog(data_dir / bundle / f) for lang, f in spec["targets"].items()}
        files = {lang: f"{bundle}/{f}" for lang, f in spec["targets"].items()}
        issues = run_qa(source, targets, cfg, termbase, reviewer, files)
        all_issues.extend(issues)
        detected.extend((bundle, i.lang, i.key, i.check) for i in issues)
        # safe auto-fixes, written in the original format
        fixed_targets = {}
        for lang, f in spec["targets"].items():
            fixed = apply_autofixes(source, targets[lang], issues, lang, cfg)
            dump_catalog(fixed, out_dir / "fixed" / bundle / f, source=source, lang=lang)
            fixed_targets[lang] = load_catalog(out_dir / "fixed" / bundle / f)
        residual = run_qa(source, fixed_targets, cfg, termbase, reviewer, files)
        residual_issues.extend(residual)
        per_bundle[bundle] = {"issues": len(issues), "after_autofix": len(residual),
                              "ci_exit_code": exit_code(issues), "ci_exit_code_after_fix": exit_code(residual)}

    gt = [(t["bundle"], t["lang"], t["key"], t["check"]) for t in truth]
    overall, per_check, fps, fns = evaluate(detected, gt)
    langs = by_language(detected, gt)

    # clean baseline (false positives on defect-free translations)
    clean_src = load_catalog(data_dir / "clean" / "en.json")
    clean_tgts = {l: load_catalog(data_dir / "clean" / f"{l}.json") for l in ("id", "es", "fr")}
    clean_issues = run_qa(clean_src, clean_tgts, cfg, termbase, reviewer)

    autofixable = sum(1 for i in all_issues if i.autofix)
    metrics = {
        "n_source_strings": gen["n_source_strings"],
        "n_target_segments": gen["n_source_strings"] * 3 * len(BUNDLES),
        "n_injected_defects": len(gt),
        "n_issues_detected": len(all_issues),
        "severity": {s: sum(1 for i in all_issues if i.severity == s) for s in ("error", "warning", "info")},
        "overall": overall,
        "per_language": langs,
        "per_check": per_check,
        "false_positives": [list(x) for x in fps],
        "false_negatives": [list(x) for x in fns],
        "autofixable_issues": autofixable,
        "issues_after_autofix": len(residual_issues),
        "clean_baseline_issues": len(clean_issues),
        "per_bundle": per_bundle,
        "summary_by_lang": summarize(all_issues),
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "issues.json").write_text(json.dumps([i.to_dict() for i in all_issues], ensure_ascii=False, indent=2),
                                         encoding="utf-8")

    chart_issues_by_type(all_issues, out_dir / "issues_by_type.png")
    chart_precision_recall(per_check, out_dir / "precision_recall.png")
    summary = {"Injected defects": len(gt), "Detected issues": len(all_issues),
               "Precision": overall["precision"], "Recall": overall["recall"], "F1": overall["f1"],
               "Safe auto-fixes": autofixable, "Issues after auto-fix": len(residual_issues),
               "Issues on clean (defect-free) catalogs": len(clean_issues)}
    write_html(all_issues, out_dir / "report.html", "Pocketleaf (fictional) – localization QA report",
               summary, ["issues_by_type.png", "precision_recall.png"])
    write_xlsx(all_issues, out_dir / "report.xlsx", {"overall": overall, "per_check": per_check})

    if verbose:
        print(f"Source strings: {gen['n_source_strings']} | target segments: {metrics['n_target_segments']}")
        print(f"Injected defects: {len(gt)} | detected issues: {len(all_issues)}")
        print(f"Precision {overall['precision']:.3f}  Recall {overall['recall']:.3f}  F1 {overall['f1']:.3f}")
        for c, m in per_check.items():
            print(f"  {c:14s} P={m['precision']:.2f} R={m['recall']:.2f} (tp={m['tp']} fp={m['fp']} fn={m['fn']})")
        print(f"Safe auto-fixes: {autofixable} | issues after auto-fix: {len(residual_issues)}")
        print(f"Issues on clean catalogs: {len(clean_issues)}")
        for b, d in per_bundle.items():
            print(f"  {b}: {d}")
        print(f"Reports written to {out_dir}")
    return metrics


def seed_sweep(seeds, verbose: bool = False) -> dict:
    """Re-generate the benchmark with different seeds and report P/R spread."""
    import statistics
    import tempfile

    rows = []
    for sd in seeds:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            gen = generate(data_dir, sd)
            cfg = QAConfig.from_yaml(data_dir / "qa_config.yaml")
            tb = load_termbase(data_dir / "termbase.csv")
            truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))
            det = []
            for bundle, spec in BUNDLES.items():
                src = load_catalog(data_dir / bundle / spec["source"])
                tg = {l: load_catalog(data_dir / bundle / f) for l, f in spec["targets"].items()}
                det.extend((bundle, i.lang, i.key, i.check) for i in run_qa(src, tg, cfg, tb, OfflineReviewer()))
            o, _, _, _ = evaluate(det, [(t["bundle"], t["lang"], t["key"], t["check"]) for t in truth])
            rows.append({"seed": sd, **o})
    p = [r["precision"] for r in rows]
    r = [r["recall"] for r in rows]
    return {"seeds": list(seeds), "precision_mean": round(statistics.mean(p), 4), "precision_min": min(p),
            "recall_mean": round(statistics.mean(r), 4), "recall_min": min(r), "recall_max": max(r), "runs": rows}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--out", default=str(ROOT / "outputs"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--sweep", type=int, default=20, help="number of extra seeds for the robustness sweep (0=off)")
    a = ap.parse_args(argv)
    metrics = run(Path(a.data), Path(a.out), a.seed)
    if a.sweep:
        sw = seed_sweep(range(1, a.sweep + 1))
        metrics["seed_sweep"] = sw
        Path(a.out, "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Seed sweep ({a.sweep} seeds): precision mean {sw['precision_mean']:.3f} (min {sw['precision_min']:.3f}), "
              f"recall mean {sw['recall_mean']:.3f} (range {sw['recall_min']:.3f}-{sw['recall_max']:.3f})")


if __name__ == "__main__":
    main()
