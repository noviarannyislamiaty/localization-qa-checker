"""QA configuration (loadable from YAML) and the CSV termbase."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

# CLDR-style plural categories: (required, allowed)
DEFAULT_PLURAL_RULES: Dict[str, Tuple[List[str], List[str]]] = {
    "en": (["one", "other"], ["one", "other"]),
    "id": (["other"], ["other"]),
    "es": (["one", "other"], ["one", "many", "other"]),
    "fr": (["one", "other"], ["one", "many", "other"]),
}

# (thousands separators accepted, decimal separator)
DEFAULT_NUMBER_FORMATS: Dict[str, Tuple[str, str]] = {
    "en": (",", "."),
    "id": (".", ","),
    "es": (".", ","),
    "fr": ("\u00a0\u202f ", ","),
}

# Expected date order for numeric dates
DEFAULT_DATE_ORDER: Dict[str, str] = {"en": "MDY", "id": "DMY", "es": "DMY", "fr": "DMY"}


@dataclass
class QAConfig:
    source_lang: str = "en"
    brands: List[str] = field(default_factory=list)
    ui_limits: Dict[str, int] = field(default_factory=dict)
    max_expansion_ratio: float = 2.0
    expansion_min_source_len: int = 12
    allow_untranslated: List[str] = field(default_factory=list)
    plural_rules: Dict[str, Tuple[List[str], List[str]]] = field(
        default_factory=lambda: dict(DEFAULT_PLURAL_RULES))
    number_formats: Dict[str, Tuple[str, str]] = field(
        default_factory=lambda: dict(DEFAULT_NUMBER_FORMATS))
    date_order: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_DATE_ORDER))
    french_punctuation_spacing: bool = True

    @classmethod
    def from_dict(cls, d: dict) -> "QAConfig":
        cfg = cls()
        for k, v in (d or {}).items():
            if not hasattr(cfg, k):
                raise ValueError(f"Unknown config key: {k}")
            if k == "plural_rules":
                v = {lang: (list(r[0]), list(r[1])) for lang, r in v.items()}
                merged = dict(DEFAULT_PLURAL_RULES)
                merged.update(v)
                v = merged
            setattr(cfg, k, v)
        return cfg

    @classmethod
    def from_yaml(cls, path: str | Path) -> "QAConfig":
        return cls.from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


@dataclass
class TermEntry:
    source: str
    lang: str
    target: str
    forbidden: List[str]
    note: str = ""


def load_termbase(path: str | Path) -> List[TermEntry]:
    """CSV columns: source_term, lang, target_term, forbidden (semicolon-separated), note."""
    entries: List[TermEntry] = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        required = {"source_term", "lang", "target_term", "forbidden"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Termbase must have columns {sorted(required)}")
        for row in reader:
            forb = [t.strip() for t in (row.get("forbidden") or "").split(";") if t.strip()]
            entries.append(TermEntry(row["source_term"].strip(), row["lang"].strip(),
                                     row["target_term"].strip(), forb, (row.get("note") or "").strip()))
    return entries
