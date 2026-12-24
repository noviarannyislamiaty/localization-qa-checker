"""Seeded generator for the demo: a fictional budgeting app ("Pocketleaf", fictional)
with clean EN/ID/ES/FR strings, then injected defects with a ground-truth list.

Run:  python -m locqa.sample_data  [--out data] [--seed 7]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

from .parsers import dump_catalog

NB = "\u202f"  # narrow no-break space (French typography)
NBSP = "\u00a0"

# key: (en, id, es, fr)
STRINGS: Dict[str, Tuple[str, str, str, str]] = {
    "app_title": ("Pocketleaf", "Pocketleaf", "Pocketleaf", "Pocketleaf"),
    "home_title": ("Your budget at a glance", "Ringkasan anggaran Anda",
                   "Tu presupuesto de un vistazo", "Votre budget en un coup d'œil"),
    "greeting": ("Welcome back, {name}!", "Selamat datang kembali, {name}!",
                 "¡Bienvenido de nuevo, {name}!", "Bon retour, {name} !"),
    "save_button": ("Save", "Simpan", "Guardar", "Enregistrer"),
    "save_settings_button": ("Save", "Simpan", "Guardar", "Enregistrer"),
    "save_goal_button": ("Save", "Simpan", "Guardar", "Enregistrer"),
    "cancel_button": ("Cancel", "Batal", "Cancelar", "Annuler"),
    "cancel_dialog": ("Cancel", "Batal", "Cancelar", "Annuler"),
    "cancel_sync": ("Cancel", "Batal", "Cancelar", "Annuler"),
    "add_expense": ("Add expense", "Tambah pengeluaran", "Añadir gasto", "Ajouter une dépense"),
    "expense_saved": ("Expense saved.", "Pengeluaran disimpan.", "Gasto guardado.", "Dépense enregistrée."),
    "delete_confirm": ("Delete this expense?", "Hapus pengeluaran ini?", "¿Eliminar este gasto?",
                       "Supprimer cette dépense ?"),
    "receipts_count": ("{count, plural, one {# receipt} other {# receipts}}",
                       "{count, plural, other {# struk}}",
                       "{count, plural, one {# recibo} other {# recibos}}",
                       "{count, plural, one {# reçu} other {# reçus}}"),
    "days_left": ("{count, plural, one {# day left in this budget} other {# days left in this budget}}",
                  "{count, plural, other {Sisa # hari dalam anggaran ini}}",
                  "{count, plural, one {Queda # día en este presupuesto} other {Quedan # días en este presupuesto}}",
                  "{count, plural, one {Il reste # jour dans ce budget} other {Il reste # jours dans ce budget}}"),
    "sync_status": ("LeafSync last ran %1$s ago.", "LeafSync terakhir berjalan %1$s yang lalu.",
                    "LeafSync se ejecutó por última vez hace %1$s.", "LeafSync s'est exécuté il y a %1$s."),
    "items_synced": ("Synced %d of %d items", "%d dari %d item disinkronkan",
                     "Sincronizados %d de %d elementos", "%d éléments sur %d synchronisés"),
    "terms_link": ('By continuing you accept the <a href="/terms">Terms of Use</a>.',
                   'Dengan melanjutkan, Anda menerima <a href="/terms">Ketentuan Penggunaan</a>.',
                   'Al continuar, aceptas las <a href="/terms">Condiciones de uso</a>.',
                   'En continuant, vous acceptez les <a href="/terms">Conditions d\'utilisation</a>.'),
    "bold_warning": ("<b>Warning:</b> this cannot be undone.",
                     "<b>Peringatan:</b> tindakan ini tidak dapat dibatalkan.",
                     "<b>Advertencia:</b> esta acción no se puede deshacer.",
                     f"<b>Attention{NB}:</b> cette action est irréversible."),
    "limit_info": ("Your monthly limit is 1,250.50 credits.", "Batas bulanan Anda adalah 1.250,50 kredit.",
                   "Tu límite mensual es de 1.250,50 créditos.",
                   f"Votre limite mensuelle est de 1{NBSP}250,50 crédits."),
    "renewal_date": ("Pocketleaf Plus renews on 12/31/2026.", "Pocketleaf Plus diperpanjang pada 31/12/2026.",
                     "Pocketleaf Plus se renueva el 31/12/2026.", "Pocketleaf Plus se renouvelle le 31/12/2026."),
    "upgrade_cta": ("Upgrade to Pocketleaf Plus", "Tingkatkan ke Pocketleaf Plus", "Mejorar a Pocketleaf Plus",
                    "Passer à Pocketleaf Plus"),
    "account_title": ("Account", "Akun", "Cuenta", "Compte"),
    "account_deleted": ("Your account was deleted.", "Akun Anda telah dihapus.", "Tu cuenta se ha eliminado.",
                        "Votre compte a été supprimé."),
    "budget_exceeded": ("You have exceeded your budget by {amount}.", "Anda telah melebihi anggaran sebesar {amount}.",
                        "Has superado tu presupuesto en {amount}.", "Vous avez dépassé votre budget de {amount}."),
    "tip_split": ("Tip: you can actually split one expense across two budgets.",
                  "Tips: Anda sebenarnya bisa membagi satu pengeluaran ke dua anggaran.",
                  "Consejo: en realidad puedes dividir un gasto entre dos presupuestos.",
                  f"Astuce{NB}: en fait, vous pouvez répartir une dépense sur deux budgets."),
    "library_title": ("Receipt library", "Pustaka struk", "Biblioteca de recibos", "Bibliothèque de reçus"),
    "archive_note": ("Old receipts will eventually be archived.", "Struk lama akhirnya akan diarsipkan.",
                     "Los recibos antiguos finalmente se archivarán.", "Les anciens reçus seront finalement archivés."),
    "assist_title": ("Let Pocketleaf assist you", "Biarkan Pocketleaf membantu Anda", "Deja que Pocketleaf te ayude",
                     "Laissez Pocketleaf vous aider"),
    "export_csv": ("Export CSV", "Ekspor CSV", "Exportar CSV", "Exporter en CSV"),
    "settings_tab": ("Settings", "Pengaturan", "Ajustes", "Réglages"),
    "email_label": ("Email", "Email", "Correo electrónico", "E-mail"),
    "ok_button": ("OK", "OK", "Aceptar", "OK"),
    "offline_msg": ("You are offline. Changes will sync with LeafSync later.",
                    "Anda sedang offline. Perubahan akan disinkronkan dengan LeafSync nanti.",
                    "Estás sin conexión. Los cambios se sincronizarán con LeafSync más tarde.",
                    "Vous êtes hors ligne. Les modifications seront synchronisées avec LeafSync plus tard."),
    "continue_button": ("Continue", "Lanjutkan", "Continuar", "Continuer"),
    "categories_title": ("Categories", "Kategori", "Categorías", "Catégories"),
    "report_ready": ("Your report for {month} is ready: {total} spent.",
                     "Laporan Anda untuk {month} sudah siap: {total} dibelanjakan.",
                     "Tu informe de {month} está listo: {total} gastados.",
                     f"Votre rapport pour {{month}} est prêt{NB}: {{total}} dépensés."),
    "search_hint": ("Search expenses", "Cari pengeluaran", "Buscar gastos", "Rechercher des dépenses"),
    "rate_app": ("Enjoying Pocketleaf? Rate us!", "Suka Pocketleaf? Beri kami nilai!",
                 "¿Te gusta Pocketleaf? ¡Valóranos!", f"Vous aimez Pocketleaf{NB}? Notez-nous{NB}!"),
    "balance_label": ("Balance: {amount}", "Saldo: {amount}", "Saldo: {amount}", f"Solde{NB}: {{amount}}"),
    "security_note": ("Pocketleaf never asks for your password by email.",
                      "Pocketleaf tidak pernah meminta kata sandi Anda melalui email.",
                      "Pocketleaf nunca te pedirá tu contraseña por correo electrónico.",
                      "Pocketleaf ne vous demande jamais votre mot de passe par e-mail."),
}
# fix French greeting spacing
STRINGS["greeting"] = STRINGS["greeting"][:3] + (f"Bon retour, {{name}}{NB}!",)
STRINGS["delete_confirm"] = STRINGS["delete_confirm"][:3] + (f"Supprimer cette dépense{NB}?",)

LANGS = ["id", "es", "fr"]
BRANDS = ["Pocketleaf Plus", "Pocketleaf", "LeafSync"]
UI_LIMITS = {"save_button": 12, "cancel_button": 12, "continue_button": 14, "settings_tab": 12,
             "account_title": 12, "add_expense": 22, "upgrade_cta": 30, "export_csv": 16, "ok_button": 8}
ALLOW_UNTRANSLATED = ["Email", "OK"]

TERMBASE = [
    ("budget", "id", "anggaran", "bujet", "Finance term"),
    ("budget", "es", "presupuesto", "budget", "Finance term"),
    ("budget", "fr", "budget", "", "Same word in French"),
    ("account", "id", "akun", "rekening", "App account, not bank account"),
    ("account", "es", "cuenta", "perfil", "App account"),
    ("account", "fr", "compte", "profil", "App account"),
    ("expense", "id", "pengeluaran", "biaya", ""),
    ("expense", "es", "gasto", "expensa;egreso", ""),
    ("expense", "fr", "dépense", "frais", ""),
    ("receipt", "id", "struk", "kuitansi", ""),
    ("receipt", "es", "recibo", "ticket", ""),
    ("receipt", "fr", "reçu", "ticket", ""),
]

DUP_GROUPS = [["save_button", "save_settings_button", "save_goal_button"],
              ["cancel_button", "cancel_dialog", "cancel_sync"]]
ALTERNATIVES = {  # inconsistent-but-plausible alternatives
    "Save": {"id": "Menyimpan", "es": "Salvar", "fr": "Sauvegarder"},
    "Cancel": {"id": "Batalkan", "es": "Anular", "fr": "Abandonner"},
}
DNT_CORRUPT = {"Pocketleaf": {"id": "Daun Saku", "es": "Hoja de Bolsillo", "fr": "Feuille de Poche"},
               "LeafSync": {"id": "Leafsync", "es": "Leafsync", "fr": "Leafsync"}}
FALSE_FRIEND_INJECT = {
    "tip_split": {"id": ("sebenarnya", "secara aktual"), "es": ("en realidad", "actualmente"),
                  "fr": ("en fait", "actuellement")},
    "library_title": {"id": ("Pustaka", "Librari"), "es": ("Biblioteca", "Librería"),
                      "fr": ("Bibliothèque", "Librairie")},
    "archive_note": {"id": ("akhirnya", "secara eventual"), "es": ("finalmente", "eventualmente"),
                     "fr": ("finalement", "éventuellement")},
    "assist_title": {"id": ("membantu", "mengasistensi"), "es": ("ayude", "asista"),
                     "fr": ("aider", "assister")},
}
# meaning flips that the offline lexicon reviewer is NOT designed to catch (honest blind spot)
SEMANTIC_INJECT = {
    "bold_warning": {"id": ("tidak dapat", "dapat"), "es": ("no se puede", "se puede"),
                     "fr": ("est irréversible", "est réversible")},
    "security_note": {"id": ("tidak pernah", "selalu"), "es": ("nunca", "siempre"),
                      "fr": ("ne vous demande jamais", "vous demande toujours")},
}
LENGTH_FILLER = {"id": " sekarang juga untuk melanjutkan", "es": " ahora mismo para continuar",
                 "fr": " maintenant pour continuer"}
EXTRA_KEYS = {"id": ("promo_banner_2024", "Diskon 50% untuk Pocketleaf Plus"),
              "es": ("promo_banner_2024", "50% de descuento en Pocketleaf Plus"),
              "fr": ("legacy_onboarding_tip", "Glissez pour supprimer une dépense")}
PLACEHOLDER_RENAME = {"name": {"id": "nama", "es": "nombre", "fr": "nom"},
                      "amount": {"id": "jumlah", "es": "importe", "fr": "montant"},
                      "month": {"id": "bulan", "es": "mes", "fr": "mois"}}

# how many defects of each type per language (scarce types first)
PLAN = [("number_format", 1), ("date_format", 1), ("plural", 1), ("markup", 1), ("inconsistent", 1),
        ("llm_review", 1), ("semantic", 1), ("dnt", 1), ("length", 1), ("glossary", 2), ("placeholder", 2),
        ("punctuation", 2), ("untranslated", 2), ("whitespace", 2), ("missing_key", 2), ("extra_key", 1)]


def clean_catalogs() -> Tuple[Dict[str, str], Dict[str, Dict[str, str]]]:
    src = {k: v[0] for k, v in STRINGS.items()}
    tgts = {lang: {k: v[i + 1] for k, v in STRINGS.items()} for i, lang in enumerate(LANGS)}
    return src, tgts


def _termbase_hits(src: str) -> bool:
    return any(re.search(r"(?<!\w)" + t[0], src, re.I) for t in TERMBASE)


def inject_defects(src: Dict[str, str], tgt: Dict[str, str], lang: str, rng: random.Random):
    """Return (corrupted catalog, ground-truth list). At most one defect per key."""
    out = dict(tgt)
    used: set = set()
    dup_keys = {k for g in DUP_GROUPS for k in g}
    truth: List[dict] = []

    def pick(cands):
        cands = [c for c in cands if c not in used and c in out]
        if not cands:
            return None
        k = rng.choice(sorted(cands))
        used.add(k)
        return k

    free = [k for k in src if k not in dup_keys]

    for dtype, n in PLAN:
        for _ in range(n):
            key, desc = None, ""
            if dtype == "number_format":
                key = pick(["limit_info"])
                if key:
                    out[key] = re.sub(r"1[.\u00a0 ]250,50", "1,250.50", out[key]); desc = "source-locale number"
            elif dtype == "date_format":
                key = pick(["renewal_date"])
                if key:
                    out[key] = out[key].replace("31/12/2026", "12/31/2026"); desc = "US date order kept"
            elif dtype == "plural":
                key = pick([k for k in free if "plural," in src[k]])
                if key:
                    if lang == "id":
                        out[key] = out[key].replace("other {", "one {", 1); desc = "'other' renamed to 'one'"
                    else:
                        out[key] = re.sub(r"one \{[^{}]*\}\s*", "", out[key], count=1)
                        out[key] = out[key].replace("other {", "few {", 1); desc = "branches broken"
            elif dtype == "markup":
                key = pick([k for k in free if "</" in src[k]])
                if key:
                    out[key] = re.sub(r"</(a|b)>", "", out[key], count=1); desc = "closing tag removed"
            elif dtype == "inconsistent":
                group = rng.choice(DUP_GROUPS)
                key = pick(group)
                if key:
                    out[key] = ALTERNATIVES[src[key]][lang]; desc = "alternative translation"
            elif dtype == "llm_review":
                key = pick([k for k in FALSE_FRIEND_INJECT])
                if key:
                    good, bad = FALSE_FRIEND_INJECT[key][lang]
                    out[key] = out[key].replace(good, bad, 1); desc = f"false friend '{bad}'"
            elif dtype == "semantic":
                key = pick([k for k in SEMANTIC_INJECT])
                if key:
                    good, bad = SEMANTIC_INJECT[key][lang]
                    out[key] = out[key].replace(good, bad, 1); desc = "negation flipped (outside offline lexicon)"
            elif dtype == "dnt":
                key = pick([k for k in free if any(b in src[k] for b in DNT_CORRUPT)
                            and k not in UI_LIMITS and k != "app_title"])
                if key:
                    brand = next(b for b in DNT_CORRUPT if b in out[key])
                    out[key] = out[key].replace(brand, DNT_CORRUPT[brand][lang], 1); desc = f"brand '{brand}' altered"
            elif dtype == "length":
                key = pick([k for k in free if k in UI_LIMITS and k != "ok_button" and not _termbase_hits(src[k])])
                if key:
                    out[key] = out[key] + LENGTH_FILLER[lang]; desc = "over UI limit"
            elif dtype == "glossary":
                entries = [t for t in TERMBASE if t[1] == lang and t[3]]
                cands = [k for k in free if any(t[2] in out[k] for t in entries) and k not in UI_LIMITS]
                key = pick(cands)
                if key:
                    t = next(t for t in entries if t[2] in out[key])
                    out[key] = out[key].replace(t[2], t[3].split(";")[0], 1); desc = f"'{t[2]}' -> forbidden"
            elif dtype == "placeholder":
                key = pick([k for k in free if ("{" in src[k] or "%" in src[k]) and "plural," not in src[k]])
                if key:
                    m = re.search(r"\{(\w+)\}", out[key])
                    if m and m.group(1) in PLACEHOLDER_RENAME:
                        out[key] = out[key].replace(m.group(0), "{" + PLACEHOLDER_RENAME[m.group(1)][lang] + "}", 1)
                        desc = "placeholder renamed"
                    else:
                        out[key] = re.sub(r"%(\d\$)?[sd]\s?", "", out[key], count=1); desc = "printf token dropped"
            elif dtype == "punctuation":
                key = pick([k for k in free if src[k].endswith(".") and k not in UI_LIMITS])
                if key:
                    out[key] = out[key].rstrip(".")
                    desc = "final period removed"
            elif dtype == "untranslated":
                key = pick([k for k in free if not _termbase_hits(src[k]) and src[k] not in ALLOW_UNTRANSLATED
                            and src[k][-1] not in "?!:" and ":" not in src[k] and re.search(r"[a-z]{4,}", src[k])
                            and k != "app_title" and k not in UI_LIMITS])
                if key:
                    out[key] = src[key]; desc = "target equals source"
            elif dtype == "whitespace":
                key = pick([k for k in free if k not in UI_LIMITS and " " in out[k].strip()])
                if key:
                    if rng.random() < 0.5:
                        out[key] = out[key] + " "; desc = "trailing space"
                    else:
                        out[key] = out[key].replace(" ", "  ", 1); desc = "double space"
            elif dtype == "missing_key":
                key = pick(free)
                if key:
                    del out[key]; desc = "key deleted"
            elif dtype == "extra_key":
                key, val = EXTRA_KEYS[lang]
                out[key] = val; used.add(key); desc = "obsolete key added"
            if key:
                check = "llm_review" if dtype == "semantic" else dtype
                truth.append({"lang": lang, "key": key, "check": check, "description": desc})
    return out, truth


BUNDLES = {
    "android_web": {"source": "en.json", "targets": {"id": "id.json", "es": "es.po", "fr": "fr.xml"}},
    "ios": {"source": "en.strings", "targets": {"id": "id.strings", "es": "es.strings", "fr": "fr.strings"}},
}


def generate(out_dir: str | Path = "data", seed: int = 7) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    src, tgts = clean_catalogs()
    all_truth = []
    for b_idx, (bundle, spec) in enumerate(BUNDLES.items()):
        rng = random.Random(seed * 100 + b_idx)
        dump_catalog(src, out / bundle / spec["source"])
        for lang, fname in spec["targets"].items():
            corrupted, truth = inject_defects(src, tgts[lang], lang, rng)
            dump_catalog(corrupted, out / bundle / fname, source=src, lang=lang)
            for t in truth:
                t["bundle"] = bundle
            all_truth.extend(truth)
    clean_dir = out / "clean"
    dump_catalog(src, clean_dir / "en.json")
    for lang in LANGS:
        dump_catalog(tgts[lang], clean_dir / f"{lang}.json")
    with open(out / "termbase.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["source_term", "lang", "target_term", "forbidden", "note"])
        w.writerows(TERMBASE)
    cfg = {"source_lang": "en", "brands": BRANDS, "ui_limits": UI_LIMITS, "max_expansion_ratio": 2.0,
           "allow_untranslated": ALLOW_UNTRANSLATED}
    (out / "qa_config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (out / "ground_truth.json").write_text(json.dumps(all_truth, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out / "ground_truth.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["bundle", "lang", "key", "check", "description"])
        w.writeheader()
        w.writerows(all_truth)
    return {"bundles": BUNDLES, "n_defects": len(all_truth), "n_source_strings": len(src)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate demo string files with injected defects")
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    info = generate(a.out, a.seed)
    print(f"Wrote {info['n_source_strings']} source strings, {info['n_defects']} injected defects to {a.out}")


if __name__ == "__main__":
    main()
