"""End-to-end: the demo runs offline on generated data and produces all artefacts."""
import json

import openpyxl
import pytest

from locqa.demo import run, seed_sweep


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    base = tmp_path_factory.mktemp("demo")
    metrics = run(base / "data", base / "out", seed=7, verbose=False)
    return base, metrics


def test_demo_artifacts_exist(demo):
    base, _ = demo
    out = base / "out"
    for name in ["report.html", "report.xlsx", "metrics.json", "issues.json",
                 "issues_by_type.png", "precision_recall.png"]:
        assert (out / name).exists() and (out / name).stat().st_size > 0, name
    assert (out / "fixed" / "android_web" / "es.po").exists()
    assert (out / "fixed" / "ios" / "fr.strings").exists()


def test_demo_metrics_consistent(demo):
    _, m = demo
    o = m["overall"]
    assert o["tp"] + o["fn"] == m["n_injected_defects"]
    assert o["tp"] + o["fp"] == m["n_issues_detected"]
    assert m["clean_baseline_issues"] == 0
    assert o["precision"] >= 0.9 and o["recall"] >= 0.9


def test_demo_semantic_blind_spot_is_reported_honestly(demo):
    _, m = demo
    # negation flips are outside the offline lexicon, so they must show up as misses
    assert m["per_check"]["llm_review"]["fn"] > 0
    assert all(fn[3] == "llm_review" for fn in m["false_negatives"])


def test_demo_autofix_reduces_issues_and_ci_code(demo):
    _, m = demo
    assert m["issues_after_autofix"] == m["n_issues_detected"] - m["autofixable_issues"]
    for b in m["per_bundle"].values():
        assert b["ci_exit_code"] == 1  # errors remain, CI blocks the release
        assert b["after_autofix"] < b["issues"]


def test_demo_xlsx_sheets(demo):
    base, m = demo
    wb = openpyxl.load_workbook(base / "out" / "report.xlsx")
    assert wb.sheetnames == ["Issues", "Summary", "Evaluation"]
    assert wb["Issues"].max_row == m["n_issues_detected"] + 1


def test_demo_html_contains_kpis(demo):
    base, m = demo
    html = (base / "out" / "report.html").read_text(encoding="utf-8")
    assert f"<b>{m['n_issues_detected']}</b> issues" in html and "precision_recall.png" in html


def test_demo_is_reproducible(tmp_path, demo):
    _, m = demo
    m2 = run(tmp_path / "data", tmp_path / "out", seed=7, verbose=False)
    assert m2["overall"] == m["overall"]


def test_seed_sweep_small():
    sw = seed_sweep([1, 2, 3])
    assert len(sw["runs"]) == 3 and 0 < sw["recall_min"] <= sw["recall_max"] <= 1
