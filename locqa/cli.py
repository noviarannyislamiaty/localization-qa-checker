"""Command-line interface / CI entry point.

Example:
  python -m locqa check --source data/android_web/en.json \
      --target id=data/android_web/id.json --target es=data/android_web/es.po \
      --target fr=data/android_web/fr.xml --config data/qa_config.yaml \
      --termbase data/termbase.csv --html out/report.html --xlsx out/report.xlsx --fail-on error

Exit codes: 0 = pass, 1 = issues at/above --fail-on, 2 = usage / parse error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import QAConfig, load_termbase
from .engine import apply_autofixes, exit_code, run_qa, summarize
from .llm import get_reviewer
from .parsers import ParseError, dump_catalog, load_catalog
from .report import write_html, write_xlsx


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="locqa", description="Translation QA for app string files")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="Run QA checks")
    c.add_argument("--source", required=True)
    c.add_argument("--target", action="append", required=True, metavar="LANG=PATH")
    c.add_argument("--config")
    c.add_argument("--termbase")
    c.add_argument("--review", choices=["offline", "none", "anthropic"], default="offline")
    c.add_argument("--html")
    c.add_argument("--xlsx")
    c.add_argument("--json")
    c.add_argument("--fix-dir", help="Write auto-fixed target files (same format) into this folder")
    c.add_argument("--fail-on", choices=["error", "warning", "info"], default="error")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        cfg = QAConfig.from_yaml(a.config) if a.config else QAConfig()
        termbase = load_termbase(a.termbase) if a.termbase else []
        source = load_catalog(a.source)
        targets, files = {}, {}
        for spec in a.target:
            if "=" not in spec:
                raise ValueError(f"--target must be LANG=PATH, got {spec!r}")
            lang, path = spec.split("=", 1)
            targets[lang] = load_catalog(path)
            files[lang] = Path(path).name
    except (ParseError, ValueError, OSError) as exc:
        print(f"locqa: error: {exc}", file=sys.stderr)
        return 2
    issues = run_qa(source, targets, cfg, termbase, get_reviewer(a.review), files)
    if a.html:
        write_html(issues, a.html)
    if a.xlsx:
        write_xlsx(issues, a.xlsx)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps([i.to_dict() for i in issues], ensure_ascii=False, indent=2),
                                encoding="utf-8")
    if a.fix_dir:
        for spec in a.target:
            lang, path = spec.split("=", 1)
            fixed = apply_autofixes(source, targets[lang], issues, lang, cfg)
            dump_catalog(fixed, Path(a.fix_dir) / Path(path).name, source=source, lang=lang)
    summ = summarize(issues)
    for lang, d in summ.items():
        print(f"[{lang}] " + ", ".join(f"{k}={v}" for k, v in sorted(d.items())))
    code = exit_code(issues, a.fail_on)
    print(f"{len(issues)} issues; exit code {code} (fail-on={a.fail_on})")
    return code


if __name__ == "__main__":
    sys.exit(main())
