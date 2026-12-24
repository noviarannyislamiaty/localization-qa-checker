"""HTML / XLSX / PNG report writers."""
from __future__ import annotations

import html
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Font, PatternFill, Alignment  # noqa: E402

from .checks import Issue, CHECK_NAMES  # noqa: E402

# reference categorical palette (validated light-mode slots 1-3)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
TEXT = "#191919"
TEXT2 = "#666666"
GRID = "#e5e5e5"
SEV_FILL = {"error": "F8D7DA", "warning": "FFF3CD", "info": "D1ECF1"}


def _style_ax(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart_issues_by_type(issues: List[Issue], path: str | Path, title: str = "Issues by type per language") -> Path:
    langs = sorted({i.lang for i in issues})
    counts = Counter((i.check, i.lang) for i in issues)
    checks = [c for c in CHECK_NAMES if any(counts[(c, l)] for l in langs)]
    checks = sorted(checks, key=lambda c: sum(counts[(c, l)] for l in langs))
    fig, ax = plt.subplots(figsize=(9, max(3.5, 0.42 * len(checks) + 1.2)), dpi=150)
    h = 0.8 / max(1, len(langs))
    for li, lang in enumerate(langs):
        ys = [ci + (li - (len(langs) - 1) / 2) * h for ci in range(len(checks))]
        vals = [counts[(c, lang)] for c in checks]
        ax.barh(ys, vals, height=h * 0.85, color=SERIES[li % len(SERIES)], label=lang,
                edgecolor="white", linewidth=1)
        for y, v in zip(ys, vals):
            if v:
                ax.text(v + 0.05, y, str(v), va="center", fontsize=7, color=TEXT2)
    ax.set_yticks(range(len(checks)))
    ax.set_yticklabels(checks, color=TEXT)
    ax.set_xlabel("Issues detected", color=TEXT2)
    ax.set_title(title, loc="left", color=TEXT, fontsize=12)
    ax.xaxis.get_major_locator().set_params(integer=True)
    _style_ax(ax)
    ax.legend(title="Language", frameon=False, loc="lower right")
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_precision_recall(per_check: Dict[str, dict], path: str | Path) -> Path:
    checks = sorted(per_check, key=lambda c: (per_check[c]["recall"], per_check[c]["precision"]))
    fig, ax = plt.subplots(figsize=(9, max(3.5, 0.42 * len(checks) + 1.2)), dpi=150)
    h = 0.38
    p = [per_check[c]["precision"] for c in checks]
    r = [per_check[c]["recall"] for c in checks]
    ys = range(len(checks))
    ax.barh([y + h / 2 for y in ys], p, height=h * 0.9, color=SERIES[0], label="Precision", edgecolor="white")
    ax.barh([y - h / 2 for y in ys], r, height=h * 0.9, color=SERIES[1], label="Recall", edgecolor="white")
    ax.set_yticks(list(ys))
    ax.set_yticklabels(checks, color=TEXT)
    ax.set_xlim(0, 1.08)
    ax.set_xlabel("Score vs injected-defect ground truth", color=TEXT2)
    ax.set_title("Detection precision and recall by check", loc="left", color=TEXT, fontsize=12)
    _style_ax(ax)
    ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2)
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


def write_html(issues: List[Issue], path: str | Path, title: str = "Localization QA report",
               summary: Optional[dict] = None, images: Optional[List[str]] = None) -> Path:
    sev = Counter(i.severity for i in issues)
    rows = []
    for i in issues:
        rows.append(
            f"<tr class='{i.severity}'><td>{html.escape(i.file)}</td><td>{i.lang}</td><td><code>{html.escape(i.key)}</code></td>"
            f"<td>{i.check}</td><td>{i.severity}</td><td>{html.escape(i.message)}</td>"
            f"<td>{html.escape(i.source)}</td><td>{html.escape(i.target)}</td>"
            f"<td>{html.escape(i.suggestion or '')}{' <em>(safe auto-fix)</em>' if i.autofix else ''}</td></tr>")
    summ = ""
    if summary:
        summ = "<ul>" + "".join(f"<li><b>{html.escape(str(k))}</b>: {html.escape(str(v))}</li>"
                                for k, v in summary.items()) + "</ul>"
    imgs = "".join(f"<img src='{html.escape(src)}' alt='chart' style='max-width:900px;display:block;margin:12px 0'>"
                   for src in (images or []))
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,sans-serif;color:#191919;margin:24px}}
table{{border-collapse:collapse;font-size:12px;width:100%}}
td,th{{border:1px solid #ddd;padding:4px 6px;vertical-align:top}}
th{{background:#f4f4f4;position:sticky;top:0}}
tr.error td{{background:#fbe9eb}} tr.warning td{{background:#fff8e1}} tr.info td{{background:#e8f6f8}}
.kpi span{{display:inline-block;margin-right:18px;font-size:15px}}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class="kpi"><span><b>{len(issues)}</b> issues</span><span><b>{sev.get('error', 0)}</b> errors</span>
<span><b>{sev.get('warning', 0)}</b> warnings</span><span><b>{sev.get('info', 0)}</b> info</span>
<span><b>{sum(1 for i in issues if i.autofix)}</b> safe auto-fixes</span></p>
{summ}{imgs}
<table><thead><tr><th>File</th><th>Lang</th><th>Key</th><th>Check</th><th>Severity</th><th>Message</th>
<th>Source</th><th>Target</th><th>Suggestion</th></tr></thead><tbody>
{''.join(rows)}
</tbody></table></body></html>"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path


def write_xlsx(issues: List[Issue], path: str | Path, evaluation: Optional[dict] = None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Issues"
    headers = ["file", "lang", "key", "check", "severity", "message", "source", "target", "suggestion", "autofix"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for i in issues:
        ws.append([i.file, i.lang, i.key, i.check, i.severity, i.message, i.source, i.target,
                   i.suggestion or "", "yes" if i.autofix else "no"])
        ws.cell(row=ws.max_row, column=5).fill = PatternFill("solid", fgColor=SEV_FILL[i.severity])
    widths = [16, 6, 24, 14, 9, 60, 40, 40, 40, 8]
    for idx, w in enumerate(widths):
        ws.column_dimensions[chr(65 + idx)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    ss = wb.create_sheet("Summary")
    langs = sorted({i.lang for i in issues})
    ss.append(["check"] + langs + ["total"])
    for c in ss[1]:
        c.font = Font(bold=True)
    cnt = Counter((i.check, i.lang) for i in issues)
    for chk in CHECK_NAMES:
        vals = [cnt[(chk, l)] for l in langs]
        if sum(vals):
            ss.append([chk] + vals + [sum(vals)])
    ss.append(["TOTAL"] + [sum(cnt[(c, l)] for c in CHECK_NAMES) for l in langs] + [len(issues)])
    ss.column_dimensions["A"].width = 18

    if evaluation:
        es = wb.create_sheet("Evaluation")
        es.append(["check", "tp", "fp", "fn", "precision", "recall", "f1"])
        for c in es[1]:
            c.font = Font(bold=True)
        for chk, m in evaluation["per_check"].items():
            es.append([chk, m["tp"], m["fp"], m["fn"], m["precision"], m["recall"], m["f1"]])
        o = evaluation["overall"]
        es.append(["OVERALL", o["tp"], o["fp"], o["fn"], o["precision"], o["recall"], o["f1"]])
        es.column_dimensions["A"].width = 18
    for sheet in wb.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=sheet.title == "Issues")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
