# Localization QA Checker (`locqa`)

Automated translation-quality checks for mobile/web app string files, built for a fictional client:
**Pocketleaf (fictional)**, a budgeting app that ships in English with Indonesian, Spanish and French translations.

## Client problem

Pocketleaf's translations come back from three vendors in four file formats (JSON for web, gettext `.po`,
Android `strings.xml`, iOS `.strings`). Release builds kept breaking in the same ways: a `{name}` placeholder
renamed to `{nama}`, an unclosed `<b>` tag, a translated brand name, a "Save" button that no longer fits,
`1,250.50` left in US format in the French UI, an ICU plural with the wrong categories. Reviewers caught these
by hand, late and inconsistently.

## Solution

`locqa` loads the English source plus every target file, runs 16 deterministic checks, optionally adds an
LLM review pass, and writes:

* an **HTML report** and an **XLSX workbook** (Issues / Summary / Evaluation sheets) with severity per issue,
* **safe auto-fixes** (whitespace, end punctuation, French spacing before `? ! : ;`, Spanish `¿`, locale number
  format, date order) written back in the original file format,
* a **CI exit code** (`0` pass, `1` issues at or above `--fail-on`, `2` usage/parse error),
* charts of issues by type per language and detection precision/recall.

### Checks

| Check | Severity | What it catches |
|---|---|---|
| `missing_key` / `extra_key` / `empty_target` | error / warning / error | keys absent, obsolete or empty in a target |
| `placeholder` | error | ICU `{name}` args, printf `%s %d %1$s %@` (positional order may change) |
| `plural` | error | ICU plural/select: variable, required + allowed CLDR categories per language (`id`: other only; `es`/`fr`: one, other, optional many) |
| `markup` | error | tag multiset vs source and proper nesting (`<b>`, `<a href>`, `<br/>`) |
| `dnt` | error | do-not-translate brand terms (`Pocketleaf`, `Pocketleaf Plus`, `LeafSync`), exact case |
| `glossary` | error / warning | CSV termbase: forbidden terms (error, with suggestion) and missing approved term (warning) |
| `length` | error / warning | per-key UI character limits; generic expansion ratio (default 200 %) |
| `number_format` | warning | source-locale numbers left in target (`1,250.50` vs `1.250,50` / `1 250,50`), changed values |
| `date_format` | warning | `MM/DD/YYYY` kept where the target expects `DD/MM/YYYY`, changed dates |
| `whitespace` | info | leading/trailing whitespace mismatch, double spaces |
| `punctuation` | info | end punctuation mismatch, French spacing, Spanish opening `¿` |
| `untranslated` | warning | target identical to source (allow-list + brand/placeholder-only strings skipped) |
| `inconsistent` | warning | same source text translated differently within one language (minority flagged) |
| `llm_review` | warning | meaning errors from a pluggable reviewer (offline lexicon mode by default) |

## Architecture

```
 en.json / en.strings          id.json  es.po  fr.xml  *.strings      termbase.csv   qa_config.yaml
        │                              │                                   │              │
        └──────────► parsers.py ◄──────┘   (JSON nested, PO, Android XML+plurals, iOS)    │
                         │  dict[key -> text]                              │              │
                         ▼                                                 ▼              ▼
                    engine.run_qa ──► checks.py (15 rule checks + icu.py) ◄── config / termbase
                         │        └─► llm.py ReviewProvider (OfflineReviewer | AnthropicReviewer*)
                         ▼
                 list[Issue] (lang, key, check, severity, message, suggestion, autofix)
          ┌──────────────┼───────────────────┬──────────────────────┐
          ▼              ▼                   ▼                      ▼
   report.py HTML   report.py XLSX    engine.apply_autofixes   engine.exit_code ──► CI
   + PNG charts                        ──► fixed files (same format)
                         ▲
   sample_data.py (seeded defects + ground truth) ──► evaluate.py precision / recall
```
`*` real adapter, not tested (see below).

## How to run

```bash
pip install -r requirements.txt          # matplotlib, openpyxl, pyyaml, pytest
python -m locqa.demo                     # regenerates data/, writes outputs/ (about 2 s)
```

Use it on your own files / in CI:

```bash
python -m locqa check --source data/android_web/en.json \
  --target id=data/android_web/id.json --target es=data/android_web/es.po --target fr=data/android_web/fr.xml \
  --config data/qa_config.yaml --termbase data/termbase.csv \
  --html outputs/report.html --xlsx outputs/report.xlsx --fix-dir outputs/fixed_cli --fail-on error
```

`--review offline|none|anthropic` selects the reviewer (default `offline`).

## How to test

```bash
python -m pytest -q        # 86 tests, offline, about 2 s
```

## Demo data

`python -m locqa.sample_data` (also called by the demo) writes, with seed 7:

* 40 English source strings (placeholders, printf, ICU plurals, HTML, brands, numbers, a date, duplicated
  "Save"/"Cancel" strings) and hand-written clean ID/ES/FR translations (`data/clean/`),
* two bundles: `android_web` (`en.json`, `id.json`, `es.po`, `fr.xml`) and `ios` (`*.strings`),
* injected defects with a ground-truth list (`data/ground_truth.json` / `.csv`), at most one defect per key,
* `data/termbase.csv` and `data/qa_config.yaml`.

Six of the injected defects per bundle are deliberate **blind spots**: negation flips ("cannot be undone" ->
"can be undone") that the offline lexicon reviewer is not built to catch. They are counted as misses.

## Measured results (from `outputs/demo_output.txt`, `outputs/metrics.json`)

| Metric | Value |
|---|---|
| Target segments checked | 240 (40 strings × 3 languages × 2 bundles) |
| Injected defects (ground truth) | 132 |
| Issues reported | 126 (57 error, 45 warning, 24 info) |
| Precision / Recall / F1 (strict match on bundle+lang+key+check) | **1.000 / 0.955 / 0.977** |
| Misses | 6, all `llm_review` negation flips (blind spot by design) |
| Issues on the defect-free catalogs | 0 |
| Safe auto-fixes applied | 36; issues after auto-fix: 90 (no new issues introduced) |
| CI exit code (`android_web`, fail-on error) | 1 (63 issues), see `outputs/ci_run.txt` |
| Seed sweep (20 other seeds) | precision mean 1.000 (min 1.000), recall mean 0.954 (0.947 to 0.955) |

Charts: `outputs/issues_by_type.png`, `outputs/precision_recall.png`. Reports: `outputs/report.html`,
`outputs/report.xlsx`. Auto-fixed files: `outputs/fixed/<bundle>/`.

**Read these numbers carefully.** The benchmark is synthetic and the rule checks were written knowing the
defect types, so near-perfect scores show that each check works as specified and does not fire on clean
text. They are not an estimate of accuracy on real vendor files, where wording varies far more.

## What is tested / what is not

Tested (86 pytest tests, all offline):
* every parser, including round-trips for all four formats, escapes, Android `<plurals>`, CDATA for broken
  markup, PO multi-line and header handling, malformed-input errors;
* every check, positive and negative cases (positional printf reorder allowed, `=0` plural branch allowed,
  French NBSP numbers accepted, allow-list for untranslated strings, minority-only inconsistency flags);
* auto-fix composition (several fixes on one key) and that unsafe issues are never auto-changed;
* engine de-duplication, exit-code thresholds, precision/recall math, CLI exit codes 0/1/2 and outputs;
* the full demo end to end (artifacts, metric consistency, reproducibility, seed sweep, XLSX sheets).

Not tested / limitations:
* `AnthropicReviewer` (real LLM adapter, needs `ANTHROPIC_API_KEY` and the `anthropic` package). It is
  untested here; without a key the tool falls back to the offline reviewer.
* The offline reviewer only knows a small false-friend lexicon; it misses general meaning errors
  (shown by the 6 negation-flip misses).
* The PO parser is a simple one (no `msgid_plural` handling beyond reading `msgstr[0]`, no fuzzy flags logic).
* Number/date checks cover formatted decimals/thousands and numeric `M/D/Y` dates only, not spelled-out
  dates, currencies or RTL scripts. Plural rules are configured for en/id/es/fr only.
* Not tested on real client files; all data is synthetic and the client is fictional.
