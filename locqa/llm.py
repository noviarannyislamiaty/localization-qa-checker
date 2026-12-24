"""Optional LLM review layer behind a provider interface.

* ``OfflineReviewer`` – deterministic, dependency-free, used in demo and tests.
  It flags well-known "false friend" mistranslations from a small bilingual
  lexicon (what a reviewer model is typically asked to catch).
* ``AnthropicReviewer`` – optional real adapter, only used when
  ``ANTHROPIC_API_KEY`` is set and the ``anthropic`` package is installed.
  NOT exercised by the test-suite (no network, no key).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import List, Optional, Protocol


@dataclass
class ReviewFinding:
    severity: str
    message: str
    suggestion: Optional[str] = None


class ReviewProvider(Protocol):
    name: str

    def review(self, key: str, source: str, target: str, lang: str) -> List[ReviewFinding]:
        ...


# (source trigger regex, lang, wrong target word regex, preferred target)
FALSE_FRIENDS = [
    (r"\bactually\b", "es", r"\bactualmente\b", "en realidad"),
    (r"\bactually\b", "fr", r"\bactuellement\b", "en fait"),
    (r"\bactually\b", "id", r"\bsecara aktual\b", "sebenarnya"),
    (r"\blibrary\b", "es", r"\blibrer[ií]a\b", "biblioteca"),
    (r"\blibrary\b", "fr", r"\blibrairie\b", "bibliothèque"),
    (r"\blibrary\b", "id", r"\blibrari\b", "pustaka"),
    (r"\beventually\b", "es", r"\beventualmente\b", "finalmente"),
    (r"\beventually\b", "fr", r"\béventuellement\b", "finalement"),
    (r"\beventually\b", "id", r"\bsecara eventual\b", "akhirnya"),
    (r"\bassist", "es", r"\basist(?:ir|a|e)\b", "ayude"),
    (r"\bassist", "fr", r"\bassister\b", "aider"),
    (r"\bassist", "id", r"\bmengasistensi\b", "membantu"),
]


class OfflineReviewer:
    """Deterministic mock reviewer: same input -> same findings, no network."""

    name = "offline-lexicon"

    def review(self, key: str, source: str, target: str, lang: str) -> List[ReviewFinding]:
        out: List[ReviewFinding] = []
        for trig, flang, wrong, good in FALSE_FRIENDS:
            if flang != lang or not re.search(trig, source, re.I):
                continue
            m = re.search(wrong, target, re.I)
            if m:
                sugg = target[:m.start()] + good + target[m.end():]
                out.append(ReviewFinding("warning",
                                         f"Possible false friend '{m.group(0)}' for '{re.search(trig, source, re.I).group(0)}'"
                                         f" (meaning shift); consider '{good}'", sugg))
        return out


class AnthropicReviewer:  # pragma: no cover - requires network + API key
    """Real LLM adapter (UNTESTED in this repo). Set ANTHROPIC_API_KEY to enable."""

    name = "anthropic"

    def __init__(self, model: str = "claude-sonnet-4-5", api_key: Optional[str] = None):
        import anthropic  # type: ignore

        self.client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        self.model = model

    def review(self, key: str, source: str, target: str, lang: str) -> List[ReviewFinding]:
        prompt = (
            "You are a localization reviewer. Compare the English source and the "
            f"{lang} translation of a mobile-app UI string. Report only meaning errors "
            "(mistranslation, omission, false friends). Reply with JSON: "
            '{"findings":[{"severity":"warning|error","message":"...","suggestion":"..."}]}\n'
            f"KEY: {key}\nSOURCE: {source}\nTARGET: {target}"
        )
        resp = self.client.messages.create(model=self.model, max_tokens=400,
                                           messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        try:
            data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        except ValueError:
            return []
        return [ReviewFinding(f.get("severity", "warning"), f.get("message", ""), f.get("suggestion"))
                for f in data.get("findings", [])]


def get_reviewer(mode: str = "offline") -> Optional[ReviewProvider]:
    """mode: 'offline' (default), 'none', or 'anthropic' (falls back to offline without a key)."""
    if mode == "none":
        return None
    if mode == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return AnthropicReviewer()
        except Exception:  # pragma: no cover
            return OfflineReviewer()
    return OfflineReviewer()
