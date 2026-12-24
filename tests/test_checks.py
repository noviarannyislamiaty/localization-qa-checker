import pytest

from locqa import checks as C
from locqa.config import QAConfig, TermEntry
from locqa.icu import ICUError, icu_arguments, parse_plural, printf_tokens

CFG = QAConfig(brands=["Pocketleaf Plus", "Pocketleaf", "LeafSync"], ui_limits={"btn": 10},
               allow_untranslated=["Email"])


# ---------------------------------------------------------------- ICU helpers
def test_icu_arguments_nested():
    names, plurals = icu_arguments("{count, plural, one {# item for {name}} other {# items for {name}}}")
    assert names == {"count", "name"}
    assert plurals[0][0] == "count" and set(plurals[0][1]) == {"one", "other"}


def test_icu_unbalanced():
    with pytest.raises(ICUError):
        icu_arguments("Hello {name")


def test_printf_tokens_positional_and_percent_literal():
    c = printf_tokens("%1$s has %2$d items, 100%% done, %@")
    assert c == {"1$s": 1, "2$d": 1, "@": 1}


def test_parse_plural_none_for_plain_text():
    assert parse_plural("Hello {name}") is None


# ---------------------------------------------------------------- placeholders
def test_placeholder_ok():
    assert C.check_placeholders("k", "Hi {name}", "Halo {name}", "id", CFG) == []


def test_placeholder_renamed():
    iss = C.check_placeholders("k", "Hi {name}", "Halo {nama}", "id", CFG)
    assert iss and iss[0].severity == "error" and "{name}" in iss[0].message


def test_printf_dropped():
    assert C.check_placeholders("k", "Synced %d of %d", "Sinkron dari %d", "id", CFG)


def test_printf_reordered_positional_ok():
    assert C.check_placeholders("k", "%1$s sent %2$d", "%2$d dikirim oleh %1$s", "id", CFG) == []


# ---------------------------------------------------------------- markup
def test_markup_missing_close():
    iss = C.check_markup("k", "<b>Warn:</b> x", "<b>Awas: x", "id", CFG)
    assert iss and "not properly" in iss[0].message


def test_markup_ok_and_reordered_text():
    assert C.check_markup("k", 'Accept <a href="/t">terms</a>.', 'Terima <a href="/t">ketentuan</a>.', "id", CFG) == []


def test_markup_wrong_nesting():
    assert C.check_markup("k", "<b><i>x</i></b>", "<b><i>x</b></i>", "fr", CFG)


# ---------------------------------------------------------------- plural
SRC_PL = "{count, plural, one {# file} other {# files}}"


def test_plural_ok_id_only_other():
    assert C.check_plural("k", SRC_PL, "{count, plural, other {# berkas}}", "id", CFG) == []


def test_plural_missing_one_in_spanish():
    iss = C.check_plural("k", SRC_PL, "{count, plural, other {# archivos}}", "es", CFG)
    assert iss and "missing required" in iss[0].message


def test_plural_invalid_category_for_indonesian():
    iss = C.check_plural("k", SRC_PL, "{count, plural, one {# berkas} other {# berkas}}", "id", CFG)
    assert iss and "not used in id" in iss[0].message


def test_plural_target_not_plural():
    assert C.check_plural("k", SRC_PL, "# archivos", "es", CFG)


def test_plural_explicit_zero_allowed():
    tgt = "{count, plural, =0 {Aucun fichier} one {# fichier} other {# fichiers}}"
    assert C.check_plural("k", SRC_PL, tgt, "fr", CFG) == []


# ---------------------------------------------------------------- DNT / glossary
def test_dnt_translated_brand():
    assert C.check_dnt("k", "Upgrade to Pocketleaf Plus", "Mejorar a Hoja de Bolsillo Plus", "es", CFG)


def test_dnt_case_change_flagged():
    assert C.check_dnt("k", "Sync with LeafSync", "Sinkron dengan Leafsync", "id", CFG)


def test_dnt_ok():
    assert C.check_dnt("k", "Pocketleaf Plus renews", "Pocketleaf Plus se renueva", "es", CFG) == []


TB = [TermEntry("account", "id", "akun", ["rekening"]), TermEntry("expense", "es", "gasto", ["expensa", "egreso"])]


def test_glossary_forbidden_term_with_suggestion():
    iss = C.check_glossary("k", "Your account", "Rekening Anda", "id", CFG, TB)
    assert iss[0].severity == "error" and iss[0].suggestion == "Akun Anda"


def test_glossary_missing_approved_term_warning():
    iss = C.check_glossary("k", "Add expenses", "Añadir costes", "es", CFG, TB)
    assert iss and iss[0].severity == "warning"


def test_glossary_other_language_ignored():
    assert C.check_glossary("k", "Your account", "Votre profil", "fr", CFG, TB) == []


# ---------------------------------------------------------------- length
def test_length_ui_limit():
    iss = C.check_length("btn", "Save", "Enregistrer maintenant", "fr", CFG)
    assert iss and iss[0].severity == "error"


def test_length_ratio_warning_and_markup_ignored():
    long = "x" * 40
    assert C.check_length("k", "Short message here", long, "fr", CFG)[0].severity == "warning"
    assert C.check_length("k", "Short message here", "<b>" + "y" * 20 + "</b>", "fr", CFG) == []


# ---------------------------------------------------------------- numbers / dates
def test_number_source_format_kept():
    iss = C.check_numbers("k", "Limit 1,250.50 credits", "Batas 1,250.50 kredit", "id", CFG)
    assert iss and iss[0].autofix and iss[0].suggestion == "Batas 1.250,50 kredit"


def test_number_french_nbsp_ok():
    assert C.check_numbers("k", "Limit 1,250.50", "Limite 1\u00a0250,50", "fr", CFG) == []


def test_number_value_changed():
    iss = C.check_numbers("k", "Limit 1,250.50", "Límite 1.205,50", "es", CFG)
    assert iss and not iss[0].autofix


def test_format_number_helper():
    assert C.format_number(1234567.5, 2, "id", CFG) == "1.234.567,50"
    assert C.format_number(1234567.5, 2, "fr", CFG) == "1\u00a0234\u00a0567,50"


def test_date_us_order_kept():
    iss = C.check_dates("k", "Renews on 12/31/2026.", "Se renueva el 12/31/2026.", "es", CFG)
    assert iss and iss[0].suggestion == "Se renueva el 31/12/2026."


def test_date_ok_and_missing():
    assert C.check_dates("k", "On 12/31/2026", "Le 31/12/2026", "fr", CFG) == []
    assert C.check_dates("k", "On 12/31/2026", "Le 30/12/2026", "fr", CFG)


# ---------------------------------------------------------------- whitespace / punctuation
def test_whitespace_trailing_and_double():
    iss = C.check_whitespace("k", "Save now", "Simpan  sekarang ", "id", CFG)
    assert iss and iss[0].suggestion == "Simpan sekarang"


def test_whitespace_preserves_intentional_source_spacing():
    assert C.check_whitespace("k", " Indented", " Menjorok", "id", CFG) == []


def test_punctuation_missing_period_fix():
    iss = C.check_punctuation("k", "Expense saved.", "Gasto guardado", "es", CFG)
    assert iss[0].suggestion == "Gasto guardado."


def test_punctuation_after_placeholder_end():
    iss = C.check_punctuation("k", "Over by {amount}.", "Lebih {amount}", "id", CFG)
    assert iss and iss[0].suggestion == "Lebih {amount}."


def test_punctuation_french_spacing_fix():
    iss = C.check_punctuation("k", "Delete?", "Supprimer?", "fr", CFG)
    assert iss and iss[0].suggestion == "Supprimer\u202f?"


def test_punctuation_spanish_inverted_question():
    iss = C.check_punctuation("k", "Delete?", "Eliminar?", "es", CFG)
    assert iss and iss[0].suggestion == "¿Eliminar?"


def test_punctuation_plural_strings_skipped():
    assert C.check_punctuation("k", SRC_PL, "{count, plural, other {# berkas}}", "id", CFG) == []


# ---------------------------------------------------------------- untranslated / keys / inconsistency
def test_untranslated_and_allow_list():
    assert C.check_untranslated("k", "Categories", "Categories", "fr", CFG)
    assert C.check_untranslated("k", "Email", "Email", "id", CFG) == []
    assert C.check_untranslated("k", "Pocketleaf", "Pocketleaf", "id", CFG) == []
    assert C.check_untranslated("k", "OK", "OK", "fr", CFG) == []


def test_check_keys_missing_extra_empty():
    iss = C.check_keys({"a": "A", "b": "B", "c": "C"}, {"a": "x", "c": " ", "z": "q"}, "fr")
    kinds = {(i.key, i.check) for i in iss}
    assert kinds == {("b", "missing_key"), ("c", "empty_target"), ("z", "extra_key")}


def test_inconsistent_flags_minority():
    src = {"k1": "Save", "k2": "Save", "k3": "Save", "k4": "Other"}
    tgt = {"k1": "Simpan", "k2": "Menyimpan", "k3": "Simpan", "k4": "Lain"}
    iss = C.check_inconsistent(src, tgt, "id")
    assert [i.key for i in iss] == ["k2"] and iss[0].suggestion == "Simpan"
