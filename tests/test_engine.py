import json
from pathlib import Path

import pytest

from locqa.cli import main as cli_main
from locqa.config import QAConfig, load_termbase
from locqa.engine import apply_autofixes, exit_code, run_qa, summarize
from locqa.evaluate import evaluate
from locqa.llm import OfflineReviewer, get_reviewer
from locqa.sample_data import clean_catalogs, generate, inject_defects

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


@pytest.fixture(scope="module")
def cfg_tb():
    return QAConfig.from_yaml(DATA / "qa_config.yaml"), load_termbase(DATA / "termbase.csv")


def test_clean_catalogs_have_zero_issues(cfg_tb):
    cfg, tb = cfg_tb
    src, tgts = clean_catalogs()
    assert run_qa(src, tgts, cfg, tb, OfflineReviewer()) == []


def test_issues_are_unique_per_key_and_check(cfg_tb):
    cfg, tb = cfg_tb
    src = {"k": "Hi {name}."}
    iss = run_qa(src, {"id": {"k": "Halo {nama}"}}, cfg, tb)
    keys = [(i.lang, i.key, i.check) for i in iss]
    assert len(keys) == len(set(keys))
    assert {i.check for i in iss} == {"placeholder", "punctuation"}


def test_injection_is_deterministic():
    import random
    src, tgts = clean_catalogs()
    a = inject_defects(src, tgts["fr"], "fr", random.Random(3))
    b = inject_defects(src, tgts["fr"], "fr", random.Random(3))
    assert a == b


def test_injection_one_defect_per_key():
    import random
    src, tgts = clean_catalogs()
    _, truth = inject_defects(src, tgts["es"], "es", random.Random(11))
    keys = [t["key"] for t in truth]
    assert len(keys) == len(set(keys))


def test_offline_reviewer_detects_false_friend_and_is_deterministic():
    r = OfflineReviewer()
    f1 = r.review("k", "Receipt library", "Librería de recibos", "es")
    f2 = r.review("k", "Receipt library", "Librería de recibos", "es")
    assert f1 == f2 and f1 and f1[0].suggestion == "biblioteca de recibos"
    assert r.review("k", "Receipt library", "Biblioteca de recibos", "es") == []


def test_get_reviewer_modes(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert get_reviewer("none") is None
    assert isinstance(get_reviewer("anthropic"), OfflineReviewer)  # falls back without key


def test_autofix_composes_and_resolves(cfg_tb):
    cfg, tb = cfg_tb
    src = {"k": "Limit is 1,250.50 on 12/31/2026."}
    tgt = {"k": "Batas  1,250.50 pada 12/31/2026 "}
    iss = run_qa(src, {"id": tgt}, cfg, tb)
    fixed = apply_autofixes(src, tgt, iss, "id", cfg)
    assert fixed["k"] == "Batas 1.250,50 pada 31/12/2026."
    assert run_qa(src, {"id": fixed}, cfg, tb) == []
    assert tgt["k"].startswith("Batas  ")  # input untouched


def test_autofix_does_not_touch_unsafe_issues(cfg_tb):
    cfg, tb = cfg_tb
    src = {"k": "Hi {name}"}
    tgt = {"k": "Halo {nama}"}
    iss = run_qa(src, {"id": tgt}, cfg, tb)
    assert apply_autofixes(src, tgt, iss, "id", cfg) == tgt


def test_exit_code_thresholds(cfg_tb):
    cfg, tb = cfg_tb
    iss = run_qa({"k": "Saved."}, {"id": {"k": "Disimpan"}}, cfg, tb)  # info only
    assert exit_code(iss, "error") == 0 and exit_code(iss, "info") == 1
    with pytest.raises(ValueError):
        exit_code(iss, "fatal")


def test_summarize_counts():
    from locqa.checks import Issue
    s = summarize([Issue("id", "a", "markup", "error", ""), Issue("id", "b", "markup", "error", ""),
                   Issue("fr", "a", "dnt", "error", "")])
    assert s == {"id": {"markup": 2}, "fr": {"dnt": 1}}


def test_evaluate_math():
    det = [("b", "id", "k1", "markup"), ("b", "id", "k2", "dnt"), ("b", "id", "k3", "length")]
    gt = [("b", "id", "k1", "markup"), ("b", "id", "k2", "dnt"), ("b", "id", "k9", "plural")]
    overall, per, fps, fns = evaluate(det, gt)
    assert overall["tp"] == 2 and overall["fp"] == 1 and overall["fn"] == 1
    assert overall["precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert per["plural"]["recall"] == 0.0 and fps == [("b", "id", "k3", "length")]


def test_evaluate_empty():
    overall, _, _, _ = evaluate([], [])
    assert overall["precision"] == 0.0 and overall["recall"] == 0.0


def test_generated_bundle_every_check_type_detected(tmp_path, cfg_tb):
    generate(tmp_path, seed=5)
    truth = json.loads((tmp_path / "ground_truth.json").read_text(encoding="utf-8"))
    assert {t["check"] for t in truth} >= {"placeholder", "markup", "plural", "glossary", "dnt", "length",
                                           "number_format", "date_format", "whitespace", "punctuation",
                                           "untranslated", "inconsistent", "missing_key", "extra_key",
                                           "llm_review"}


# ---------------------------------------------------------------- CLI
def _cli_args(tmp_path, extra=()):
    b = DATA / "android_web"
    return ["check", "--source", str(b / "en.json"), "--target", f"id={b / 'id.json'}",
            "--target", f"es={b / 'es.po'}", "--target", f"fr={b / 'fr.xml'}",
            "--config", str(DATA / "qa_config.yaml"), "--termbase", str(DATA / "termbase.csv"), *extra]


def test_cli_fails_on_defective_files(tmp_path, capsys):
    code = cli_main(_cli_args(tmp_path, ["--html", str(tmp_path / "r.html"), "--xlsx", str(tmp_path / "r.xlsx"),
                                         "--json", str(tmp_path / "r.json"), "--fix-dir", str(tmp_path / "fix")]))
    assert code == 1
    assert (tmp_path / "r.html").stat().st_size > 1000
    assert (tmp_path / "r.xlsx").exists() and (tmp_path / "fix" / "fr.xml").exists()
    issues = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert issues and {"lang", "key", "check", "severity"} <= set(issues[0])


def test_cli_passes_on_clean_files(tmp_path):
    c = DATA / "clean"
    code = cli_main(["check", "--source", str(c / "en.json"), "--target", f"id={c / 'id.json'}",
                     "--target", f"fr={c / 'fr.json'}", "--config", str(DATA / "qa_config.yaml"),
                     "--termbase", str(DATA / "termbase.csv"), "--fail-on", "info"])
    assert code == 0


def test_cli_usage_errors(tmp_path):
    assert cli_main(["check", "--source", str(tmp_path / "missing.json"), "--target", "id=x.json"]) == 2
    assert cli_main(["check", "--source", str(DATA / "clean" / "en.json"), "--target", "noequals"]) == 2
    assert cli_main(["bogus"]) == 2
