"""Structural gate for the Afterlife Settings page string base.

The Afterlife page (afterlife/java/settings/com/deathui/afterlife/settings/) looks
every label up by a string name and falls back to English baked into the Java, so
English works with no resources shipped.  afterlife/strings/values/strings.xml is
that English base, written out as an Android <resources> file; translations will
arrive later as sibling values-<locale>/strings.xml files.

This test parses the Java files of the page, derives the COMPLETE set of string
keys the page references together with their authoritative English text, and then:

  * asserts the base contains every referenced key -- a page key with no English
    string fails the build (the gate);
  * asserts each base string equals the Java fallback verbatim;
  * asserts the base holds no string that the page no longer uses, so that nobody
    translates it;
  * for every translation that exists (values-<locale>/strings.xml), asserts it
    adds no unknown key, keeps the exact same printf/positional placeholder
    multiset per string, and -- for non-English locales -- leaves no value
    byte-identical to the English base (an untranslated-string leak check).

Only the base exists today, so the per-locale loop is vacuous but stays correct
and ready for the first values-<locale>/ drop.

Pure standard library.  Run with:  python3 -m unittest tests.test_afterlife_strings
"""
import re
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SETTINGS = REPO / "afterlife/java/settings/com/deathui/afterlife/settings"
TOGGLES_JAVA = SETTINGS / "Toggles.java"
STRINGS_JAVA = SETTINGS / "Strings.java"
FRAGMENT_JAVA = SETTINGS / "AfterlifeFragment.java"

STRINGS_DIR = REPO / "afterlife/strings"
BASE_XML = STRINGS_DIR / "values" / "strings.xml"
LOCALES_TXT = STRINGS_DIR / "locales.txt"

# Frozen stock Settings APK: an audit input, never committed, present only in the
# scratchpad.  When it is gone the locale-list test skips (English-first).
FROZEN_APK = Path(
    "/tmp/claude-0/s/875388990042/scratchpad/al/orig/"
    "priv-app__SecSettings__SecSettings.apk"
)

# --- parsing the Java (mirrors how values/strings.xml was generated) ----------
# A Java double-quoted string literal (apostrophes are literal inside it; handles
# escaped quotes just in case).
_STR_LIT = re.compile(r'"((?:[^"\\]|\\.)*)"')
_NEW_T = re.compile(r"\bnew\s+T\s*\(")
# str(ctx, "key", "english fallback") and Strings.str(ctx, "key", "english").
_STR_CALL = re.compile(
    r'(?:Strings\.)?str\s*\(\s*ctx\s*,\s*"([^"]+)"\s*,\s*"((?:[^"\\]|\\.)*)"\s*\)'
)


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _unescape_java(text):
    # Minimal Java-string unescape.
    return (
        text.replace('\\"', '"')
        .replace("\\\\", "\\")
        .replace("\\n", "\n")
        .replace("\\t", "\t")
    )


def _parse_toggles(text):
    """(key, cat, card, enTitle, enSummary) for each `new T(...)` row.

    The T constructor is T(key, cat, card, enTitle, enSummary, restart), so the
    first five string literals after `new T(` are exactly those fields.
    """
    rows = []
    for match in _NEW_T.finditer(text):
        literals = [
            _unescape_java(lit) for lit in _STR_LIT.findall(text[match.end():])[:5]
        ]
        if len(literals) < 5:
            raise ValueError("new T(...) with fewer than five string literals")
        rows.append(tuple(literals))
    if not rows:
        raise ValueError("no toggles parsed from Toggles.java")
    return rows


def _parse_str_calls(text):
    """(key, english) for every str(ctx, "key", "english") call."""
    return [(key, _unescape_java(val)) for key, val in _STR_CALL.findall(text)]


def _parse_cats(frag_text):
    """The category ids the page iterates, from the CATS array."""
    match = re.search(r"CATS\s*=\s*\{([^}]*)\}", frag_text)
    if not match:
        raise ValueError("could not find the CATS array in AfterlifeFragment.java")
    cats = _STR_LIT.findall(match.group(1))
    if not cats:
        raise ValueError("CATS array parsed empty")
    return cats


def referenced_strings():
    """Return {key: authoritative English} for every string the page looks up."""
    toggles = _parse_toggles(_read(TOGGLES_JAVA))
    # Strings.cat / Strings.card provide the category and card English.
    strings_calls = dict(_parse_str_calls(_read(STRINGS_JAVA)))
    # page chrome: every other file that looks a string up
    chrome_calls = [call for path in sorted(SETTINGS.glob("*.java")) if path != STRINGS_JAVA
                    for call in _parse_str_calls(_read(path))]
    cats = _parse_cats(_read(FRAGMENT_JAVA))

    # distinct card ids in Toggles.ALL, in first-appearance order
    card_ids = []
    for _key, _cat, card, _title, _summary in toggles:
        if card not in card_ids:
            card_ids.append(card)

    referenced = {}

    def put(key, english):
        if key in referenced and referenced[key] != english:
            raise ValueError("conflicting English for %r" % key)
        referenced[key] = english

    # toggle titles and summaries
    for key, _cat, _card, en_title, en_summary in toggles:
        put("afterlife_%s_title" % key, en_title)
        put("afterlife_%s_summary" % key, en_summary)
    # one category label per id the page shows
    for cid in cats:
        key = "afterlife_cat_%s" % cid
        if key not in strings_calls:
            raise ValueError("Strings.cat has no English for category %r" % cid)
        put(key, strings_calls[key])
    # one card label per distinct card id used by a toggle
    for cid in card_ids:
        key = "afterlife_card_%s" % cid
        if key not in strings_calls:
            raise ValueError("Strings.card has no English for card %r" % cid)
        put(key, strings_calls[key])
    # page chrome (header, actions, restart menu)
    for key, english in chrome_calls:
        put(key, english)

    return referenced


# --- parsing an Android strings.xml -------------------------------------------
def _unescape_android(text):
    """Android's resource files need a backslash before quotation marks and apostrophes."""
    return re.sub(r"\\(.)", lambda found: {"n": "\n", "t": "\t"}.get(found.group(1), found.group(1)), text)


def load_strings_xml(path):
    """{name: text} for an Android <resources> file; raises on duplicate keys."""
    root = ET.parse(path).getroot()
    result = {}
    for element in root.findall("string"):
        name = element.get("name")
        if name is None:
            continue
        if name in result:
            raise ValueError("duplicate string %r in %s" % (name, path))
        result[name] = _unescape_android(element.text or "")
    return result


# A printf / Android positional format specifier, e.g. %s, %d, %1$s, %1$d, %.2f.
# %% is a literal percent and is not a placeholder.
_PLACEHOLDER = re.compile(r"%%|%(?:\d+\$)?[-#+ 0,(]*\d*(?:\.\d+)?[a-zA-Z]")


def placeholders(value):
    """Sorted multiset of format specifiers in a string (%% excluded)."""
    found = []
    for match in _PLACEHOLDER.finditer(value):
        token = match.group(0)
        if token != "%%":
            found.append(token)
    return sorted(found)


def _is_english_locale(locale):
    """`values` (base) and `values-en*` count as English for the leak check."""
    return locale == "" or locale.startswith("en")


def translation_files():
    """(locale, path) for every values-<locale>/strings.xml under afterlife/strings/.

    The base lives in values/ (no suffix) and is deliberately excluded here.
    """
    found = []
    if not STRINGS_DIR.is_dir():
        return found
    for entry in sorted(STRINGS_DIR.iterdir()):
        if entry.is_dir() and entry.name.startswith("values-"):
            xml = entry / "strings.xml"
            if xml.is_file():
                found.append((entry.name[len("values-"):], xml))
    return found


class AfterlifeStringBaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.referenced = referenced_strings()
        cls.base = load_strings_xml(BASE_XML)

    def test_base_has_every_referenced_key(self):
        """The gate: every string key the page looks up has an English string."""
        missing = sorted(key for key in self.referenced if key not in self.base)
        self.assertEqual(
            missing, [], "English base is missing page keys: %s" % missing
        )

    def test_base_has_nothing_else(self):
        """A string that the page no longer uses would still be translated 95 times."""
        self.assertEqual(sorted(set(self.base) - set(self.referenced)), [])

    def test_base_english_matches_java_fallbacks(self):
        """Each English string is the Java fallback verbatim (English is authoritative)."""
        wrong = {
            key: {"java": self.referenced[key], "xml": self.base.get(key)}
            for key in self.referenced
            if self.base.get(key) != self.referenced[key]
        }
        self.assertEqual(
            wrong, {}, "base English differs from the Java fallbacks: %s" % wrong
        )

    def test_base_parses_and_is_non_empty(self):
        # load_strings_xml (in setUpClass) raises on parse errors or duplicate keys.
        self.assertTrue(self.base, "values/strings.xml parsed empty")
        self.assertGreaterEqual(len(self.base), len(self.referenced))

    def test_translations_are_structurally_consistent(self):
        """Any translation must match the base's key set and placeholders, and
        (when not English) translate every value it defines."""
        base_keys = set(self.base)
        for locale, path in translation_files():
            with self.subTest(locale=locale):
                translated = load_strings_xml(path)
                unknown = sorted(k for k in translated if k not in base_keys)
                self.assertEqual(
                    unknown, [], "%s has keys absent from the base: %s" % (path, unknown)
                )
                for key, value in translated.items():
                    self.assertEqual(
                        placeholders(value),
                        placeholders(self.base[key]),
                        "%s: placeholders for %r differ from the English base"
                        % (path, key),
                    )
                if not _is_english_locale(locale):
                    for key, value in translated.items():
                        self.assertNotEqual(
                            value,
                            self.base[key],
                            "%s: %r is still the English base text (untranslated)"
                            % (path, key),
                        )

    def test_locale_list_readable(self):
        """When the frozen Settings APK is present, the committed locale-coverage
        list reads back as well-formed qualifiers.  Skips when the APK is absent."""
        if not FROZEN_APK.exists():
            self.skipTest("frozen SecSettings.apk not present (%s)" % FROZEN_APK)
        # Confirm the frozen artifact really is a resources APK.
        with zipfile.ZipFile(FROZEN_APK) as apk:
            self.assertIn(
                "resources.arsc", apk.namelist(), "frozen APK has no resources.arsc"
            )
        # The committed list (derived from the APK's decoded values-* dirs) is
        # readable and holds bare locale qualifiers, one per line.
        self.assertTrue(LOCALES_TXT.is_file(), "locales.txt is missing")
        locales = [
            line.strip()
            for line in LOCALES_TXT.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertTrue(locales, "locales.txt is empty")
        self.assertEqual(
            len(locales), len(set(locales)), "locales.txt has duplicate qualifiers"
        )
        for qualifier in locales:
            self.assertFalse(
                qualifier.startswith("values-"),
                "%r still carries the values- prefix" % qualifier,
            )
            self.assertNotEqual(qualifier, "values", "bare 'values' is not a locale")
            self.assertNotIn("/", qualifier, "%r is not a bare qualifier" % qualifier)
            self.assertNotIn(" ", qualifier, "%r has whitespace" % qualifier)
        # These locales are translation coverage only; untranslated locales do
        # NOT fail the build yet (English-first), so nothing here gates on them.


if __name__ == "__main__":
    unittest.main()
