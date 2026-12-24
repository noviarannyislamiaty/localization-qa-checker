import pytest

from locqa.parsers import (ParseError, detect_format, dump_catalog, load_catalog, parse_android_xml,
                           parse_ios_strings, parse_json, parse_po, write_android_xml, write_ios_strings,
                           write_po)

CAT = {
    "greet": "Hello, {name}!",
    "quote": 'Say "hi" and it\'s fine',
    "html": '<b>Bold</b> and <a href="/x">link</a>',
    "nl": "Line1\nLine2",
    "trail": "Ends with space ",
    "dbl": "Two  spaces",
    "plural": "{count, plural, one {# file} other {# files}}",
}


def test_json_nested_flatten():
    cat = parse_json('{"home": {"title": "Hi", "sub": {"x": "y"}}, "a": "b"}')
    assert cat == {"home.title": "Hi", "home.sub.x": "y", "a": "b"}


def test_json_rejects_non_object():
    with pytest.raises(ParseError):
        parse_json('["a"]')


def test_json_rejects_numbers():
    with pytest.raises(ParseError):
        parse_json('{"a": 3}')


def test_json_invalid():
    with pytest.raises(ParseError):
        parse_json("{oops")


def test_po_basic_and_header_skipped():
    text = 'msgid ""\nmsgstr ""\n"Language: es\\n"\n\nmsgid "Save"\nmsgstr "Guardar"\n'
    assert parse_po(text) == {"Save": "Guardar"}


def test_po_msgctxt_and_multiline():
    text = ('# comment\nmsgctxt "k1"\nmsgid "Hello"\nmsgstr ""\n"Ho"\n"la"\n\n'
            'msgctxt "k2"\nmsgid "A \\"quote\\""\nmsgstr "Una \\"cita\\""\n')
    assert parse_po(text) == {"k1": "Hola", "k2": 'Una "cita"'}


def test_po_source_as_key():
    text = 'msgctxt "k1"\nmsgid "Hello"\nmsgstr "Hola"\n'
    assert parse_po(text, use_source_as_key=True) == {"k1": "Hello"}


def test_po_malformed():
    with pytest.raises(ParseError):
        parse_po("msgid Hello\n")


def test_android_plurals_become_icu():
    xml = ('<resources><string name="a">Hi</string><plurals name="p">'
           '<item quantity="one"># file</item><item quantity="other"># files</item></plurals></resources>')
    assert parse_android_xml(xml) == {"a": "Hi", "p": "{count, plural, one {# file} other {# files}}"}


def test_android_inline_markup_preserved():
    xml = '<resources><string name="a">Hi <b>there</b> now</string></resources>'
    assert parse_android_xml(xml)["a"] == "Hi <b>there</b> now"


def test_android_bad_root():
    with pytest.raises(ParseError):
        parse_android_xml("<foo/>")


@pytest.mark.parametrize("writer,parser", [
    (write_android_xml, parse_android_xml),
    (write_ios_strings, parse_ios_strings),
])
def test_roundtrip_formats(writer, parser):
    assert parser(writer(CAT)) == CAT


def test_po_roundtrip():
    src = {k: "src " + k for k in CAT}
    assert parse_po(write_po(CAT, src, "es")) == CAT


def test_android_roundtrip_unbalanced_markup():
    cat = {"x": "<b>Never closed and it's & fine"}
    assert parse_android_xml(write_android_xml(cat)) == cat


def test_ios_comments_and_escapes():
    text = '/* c */\n// line\n"a" = "Say \\"hi\\"";\n"b" = "x\\ny";\n'
    assert parse_ios_strings(text) == {"a": 'Say "hi"', "b": "x\ny"}


def test_ios_garbage_raises():
    with pytest.raises(ParseError):
        parse_ios_strings('"a" = "b";\ngarbage')


def test_detect_format_and_unknown():
    assert detect_format("x/fr.xml") == "android"
    assert detect_format("en.STRINGS") == "ios"
    with pytest.raises(ParseError):
        detect_format("file.txt")


@pytest.mark.parametrize("ext", [".json", ".po", ".xml", ".strings"])
def test_dump_and_load_files(tmp_path, ext):
    p = tmp_path / f"cat{ext}"
    dump_catalog(CAT, p, source=CAT, lang="fr")
    assert load_catalog(p) == CAT
