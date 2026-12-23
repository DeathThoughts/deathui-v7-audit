"""Lock the Afterlife toggle manifest and the Java / rule files in step.

afterlife/toggles.json is the single source of truth for the Afterlife Settings
page (its own `_about` says the page, the translation test, the boot guard and
the docs all read it).  This suite checks that the three code artifacts that
must mirror the manifest never drift from it:

  * afterlife/java/.../settings/Toggles.java   -- the ALL[] table the page builds
  * afterlife/java/.../hooks/GuardHook.java    -- the boot guard's clear-list
  * afterlife/hooks.txt, afterlife/apphooks.txt -- the hook rules + their classes

Fact taken from the real files (not a guess): Toggles.java ALL and the GuardHook
clear-list each hold exactly 27 keys -- every one of the 25 `type:"switch"`
toggles PLUS two non-switch controls whose feature is still backed by a
`persist.sys.afterlife.<key>` property: `hideapps` (type "picker", where
services.jar) and `keybox` (type "action", where system_server).  The only two
manifest toggles that are NOT carried into Java/guard are the two *pure page
controls* `pifapps` and `pifupdate` (non-switch AND where == "page": nothing but
a button/picker on the page, no backing property).

So the manifest set that Toggles.java and GuardHook must equal is the
*property-backed* toggles -- `type == "switch" OR where != "page"` -- which is
how this suite realises the task's "restrict the comparison to switches" rule.
For every key shared by the manifest and Toggles.java, category / card / restart
all agree.  If the owner instead means `hideapps`/`keybox` to be plain switches
(or means them removed from the Java table), that is a source change to make,
and `test_03c` / `test_05b` here would then be where the intent is pinned.

Pure stdlib (json, re, unittest, pathlib).  Reads only files under the repo; no
network; nothing under /tmp.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AF = ROOT / "afterlife"

MANIFEST_PATH = AF / "toggles.json"
TOGGLES_JAVA = AF / "java/settings/com/deathui/afterlife/settings/Toggles.java"
GUARD_JAVA = AF / "java/services/com/deathui/afterlife/hooks/GuardHook.java"
RULE_FILES = [AF / "hooks.txt", AF / "apphooks.txt"]


def _require(match, what):
    """Return the regex match or fail loudly (surfaces as an import-time error)."""
    if match is None:
        raise AssertionError("could not parse %s -- file shape changed?" % what)
    return match


# --------------------------------------------------------------------------- #
# Manifest
# --------------------------------------------------------------------------- #
MANIFEST = json.loads(MANIFEST_PATH.read_text())
TOGGLES = MANIFEST["toggles"]
BY_KEY = {t["key"]: t for t in TOGGLES}
CATEGORIES = {c["id"] for c in MANIFEST["categories"]}
LEVELS = set(MANIFEST["restart_levels"])
WHERES = set(MANIFEST["where_values"])

# toggles.json declares `where_values` but no type vocabulary; the page renders
# exactly these three control kinds, so the allowed set is pinned here.  A new
# type showing up in the manifest should be a deliberate edit to this line too.
ALLOWED_TYPES = {"switch", "picker", "action"}

# Every toggle object must carry these.  "provisional" (best-guess restart flag)
# and nothing else are optional.
REQUIRED_TOGGLE_KEYS = {
    "key", "category", "card", "type", "where", "restart", "implemented", "dev",
}


def _property_backed(t):
    """A toggle gets a persist.sys.afterlife.<key> property (so Toggles.java
    tracks it and GuardHook clears it) unless it is a *pure page control*: a
    non-switch control that also lives on the page (where == "page")."""
    return t["type"] == "switch" or t["where"] != "page"


JSON_SWITCH = {t["key"] for t in TOGGLES if t["type"] == "switch"}
JSON_PROP = {t["key"] for t in TOGGLES if _property_backed(t)}
JSON_PAGE_ONLY = {t["key"] for t in TOGGLES} - JSON_PROP


# --------------------------------------------------------------------------- #
# Toggles.java  (parse the ALL[] table of `new T(...)` rows)
# --------------------------------------------------------------------------- #
def _t_rows(text):
    """Yield the raw argument string of each `new T( ... )`, respecting string
    literals so that commas/parens inside a title or summary don't split a row
    (e.g. keybox's summary `Use a keybox you import (none is shipped)`)."""
    rows, i = [], 0
    while True:
        m = re.search(r"new\s+T\s*\(", text[i:])
        if not m:
            break
        start = i + m.end()
        depth, j, instr, esc = 1, start, False, False
        while j < len(text) and depth > 0:
            c = text[j]
            if instr:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    instr = False
            elif c == '"':
                instr = True
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            j += 1
        rows.append(text[start:j - 1])
        i = j
    return rows


def _split_args(s):
    """Split a `new T(...)` argument string on top-level commas (ignoring commas
    inside string literals)."""
    out, cur, instr, esc = [], [], False, False
    for ch in s:
        if instr:
            cur.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                instr = False
        elif ch == '"':
            instr = True
            cur.append(ch)
        elif ch == ",":
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


def _unquote(tok):
    tok = tok.strip()
    if len(tok) >= 2 and tok[0] == '"' and tok[-1] == '"':
        return tok[1:-1]
    return tok


_JTXT = TOGGLES_JAVA.read_text()
JAVA_PREFIX = _require(re.search(r'PREFIX\s*=\s*"([^"]*)"', _JTXT), "Toggles.java PREFIX").group(1)
JAVA_RCONSTS = dict(re.findall(r"\b(R_[A-Z_]+)\s*=\s*(\d+)", _JTXT))

_ALL_BLOCK = _require(re.search(r"T\[\]\s+ALL\s*=\s*\{(.*?)\n\s*\};", _JTXT, re.S),
                      "Toggles.java ALL[] table").group(1)
# new T(key, cat, card, enTitle, enSummary, RESTART, setNs, setKey, setOn, setOff)
JAVA_ROWS = [_split_args(r) for r in _t_rows(_ALL_BLOCK)]
JAVA = {}
for _a in JAVA_ROWS:
    if len(_a) >= 6:
        JAVA[_unquote(_a[0])] = {
            "cat": _unquote(_a[1]),
            "card": _unquote(_a[2]),
            "restart_const": _a[5].strip(),
        }

# Map Toggles.java's R_* constants to toggles.json restart-level names.  Inferred
# from the two files: the constants are R_NONE/R_APP/R_HOME/R_SYSUI/R_SYSUI_HOME/
# R_PHONE and the levels are none/app/home/systemui/systemui_home/phone.
RESTART_MAP = {
    "R_NONE": "none",
    "R_APP": "app",
    "R_HOME": "home",
    "R_SYSUI": "systemui",
    "R_SYSUI_HOME": "systemui_home",
    "R_PHONE": "phone",
}


# --------------------------------------------------------------------------- #
# GuardHook.java  (the clear-list of property keys it zeroes)
# --------------------------------------------------------------------------- #
_GTXT = GUARD_JAVA.read_text()
GUARD_PREFIX = _require(re.search(r'PREFIX\s*=\s*"([^"]*)"', _GTXT), "GuardHook PREFIX").group(1)
_GBLOCK = _require(re.search(r"String\[\]\s+keys\s*=\s*\{(.*?)\}", _GTXT, re.S),
                   "GuardHook clear-list").group(1)
GUARD_KEYS = re.findall(r'"([^"]+)"', _GBLOCK)
GUARD = set(GUARD_KEYS)


# --------------------------------------------------------------------------- #
# hooks.txt / apphooks.txt  (rules + the hook classes they name)
# --------------------------------------------------------------------------- #
VERBS = {"take", "call", "read", "start", "open"}
# token count per verb, from the format doc at the top of hooks.txt:
#   take  METHOD               CLASS         -> 3
#   call  METHOD  CALLED  N    CLASS         -> 5
#   read  METHOD  FIELD   N    CLASS         -> 5
#   start METHOD               CLASS.name    -> 3
#   open  CLASS or MEMBER                    -> 2
EXPECTED_TOKENS = {"take": 3, "call": 5, "read": 5, "start": 3, "open": 2}
COUNT_VERBS = {"call", "read"}  # carry an integer N at token index 3
HOOK_PKG = "com.deathui.afterlife."


def _rule_lines(path):
    """(lineno, text, tokens) for each content line (not blank/comment/section)."""
    out = []
    for n, raw in enumerate(path.read_text().splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("["):
            continue
        out.append((n, s, s.split()))
    return out


def _hook_class(tokens):
    """The com.deathui hook class a rule names, or None (e.g. an `open` line).
    Handles `start` lines whose last token is `<class>.<method>` by truncating
    at the first Capitalised (class-name) segment."""
    last = tokens[-1]
    if not last.startswith(HOOK_PKG):
        return None
    segs = last.split(".")
    for i, seg in enumerate(segs):
        if seg[:1].isupper():
            return ".".join(segs[: i + 1])
    return last


RULE_LINES = {p.name: _rule_lines(p) for p in RULE_FILES}
RULE_CLASSES = set()
for _p in RULE_FILES:
    for _n, _s, _tk in RULE_LINES[_p.name]:
        _c = _hook_class(_tk)
        if _c:
            RULE_CLASSES.add(_c)


def _class_of_file(path):
    parts = path.relative_to(AF / "java").with_suffix("").as_posix().split("/")
    i = parts.index("com")
    return ".".join(parts[i:])


HOOK_FILES = {_class_of_file(p): p for p in sorted((AF / "java").rglob("*Hook.java"))}


# --------------------------------------------------------------------------- #
# 1-2 : manifest structure
# --------------------------------------------------------------------------- #
class ManifestStructureTests(unittest.TestCase):
    def test_01_toggles_json_parses(self):
        data = json.loads(MANIFEST_PATH.read_text())
        self.assertIsInstance(data, dict)
        for key in ("property_prefix", "restart_levels", "where_values",
                    "categories", "toggles", "restart_menu"):
            self.assertIn(key, data, "toggles.json missing top-level %r" % key)
        self.assertIsInstance(data["toggles"], list)
        self.assertTrue(data["toggles"])

    def test_01b_categories_and_levels_well_formed(self):
        for c in MANIFEST["categories"]:
            self.assertIn("id", c)
            self.assertIn("title_key", c)
        self.assertEqual(len(CATEGORIES), len(MANIFEST["categories"]),
                         "duplicate category id in toggles.json")
        self.assertTrue(LEVELS, "restart_levels is empty")
        self.assertIsInstance(MANIFEST["property_prefix"], str)
        self.assertTrue(MANIFEST["property_prefix"])

    def test_01c_toggle_keys_unique(self):
        keys = [t["key"] for t in TOGGLES]
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        self.assertEqual(dupes, [], "duplicate toggle key(s) in toggles.json: %s" % dupes)

    def test_02_every_toggle_entry_valid(self):
        for t in TOGGLES:
            with self.subTest(key=t.get("key")):
                missing = REQUIRED_TOGGLE_KEYS - set(t)
                self.assertEqual(missing, set(), "missing field(s): %s" % sorted(missing))
                self.assertIn(t["category"], CATEGORIES,
                              "category %r not in %s" % (t["category"], sorted(CATEGORIES)))
                self.assertIn(t["restart"], LEVELS,
                              "restart %r not in %s" % (t["restart"], sorted(LEVELS)))
                self.assertIn(t["type"], ALLOWED_TYPES,
                              "type %r not in %s" % (t["type"], sorted(ALLOWED_TYPES)))
                self.assertIn(t["where"], WHERES,
                              "where %r not in %s" % (t["where"], sorted(WHERES)))
                self.assertIsInstance(t["implemented"], bool)
                if "provisional" in t:
                    self.assertIsInstance(t["provisional"], bool)


# --------------------------------------------------------------------------- #
# 3-4 : manifest  <->  Toggles.java
# --------------------------------------------------------------------------- #
class ManifestVsJavaTests(unittest.TestCase):
    def test_java_rows_shape(self):
        self.assertEqual(len(JAVA_ROWS), len(JAVA),
                         "a Toggles.java ALL row failed to parse or has a duplicate key")
        for a in JAVA_ROWS:
            with self.subTest(row=a[:1]):
                self.assertEqual(len(a), 10,
                                 "new T(...) should have 10 args, got %d: %s" % (len(a), a))

    def test_restart_constants_cover_map(self):
        self.assertEqual(set(JAVA_RCONSTS), set(RESTART_MAP),
                         "R_* constants in Toggles.java %s != RESTART_MAP %s "
                         "(update RESTART_MAP)" % (sorted(JAVA_RCONSTS), sorted(RESTART_MAP)))
        for const, level in RESTART_MAP.items():
            self.assertIn(level, LEVELS,
                          "RESTART_MAP[%r]=%r is not a declared restart level" % (const, level))

    def test_03a_declared_switches_present_in_java(self):
        missing = sorted(JSON_SWITCH - set(JAVA))
        self.assertEqual(missing, [],
                         "switch toggles in toggles.json with no row in Toggles.java ALL: %s"
                         % missing)

    def test_03b_no_orphan_java_toggle(self):
        orphan = sorted(set(JAVA) - set(BY_KEY))
        self.assertEqual(orphan, [],
                         "keys in Toggles.java ALL that are not toggles in toggles.json: %s"
                         % orphan)

    def test_03c_java_table_equals_property_backed_set(self):
        java_only = sorted(set(JAVA) - JSON_PROP)
        json_only = sorted(JSON_PROP - set(JAVA))
        self.assertEqual(
            (java_only, json_only), ([], []),
            "Toggles.java ALL must equal the manifest's property-backed toggles "
            "(type=='switch' OR where!='page').\n"
            "  in Toggles.java but not property-backed in manifest: %s\n"
            "  property-backed in manifest but missing from Toggles.java: %s\n"
            "  (pure page controls, correctly excluded: %s)"
            % (java_only, json_only, sorted(JSON_PAGE_ONLY)))

    def test_04_category_card_restart_agree(self):
        shared = sorted(set(JAVA) & set(BY_KEY))
        self.assertTrue(shared, "no shared keys to compare -- parsing broke")
        for k in shared:
            with self.subTest(key=k):
                j = JAVA[k]
                m = BY_KEY[k]
                self.assertIn(j["restart_const"], RESTART_MAP,
                              "unknown restart constant %r for %r" % (j["restart_const"], k))
                self.assertEqual(j["cat"], m["category"],
                                 "category: Toggles.java %r vs manifest %r" % (j["cat"], m["category"]))
                self.assertEqual(j["card"], m["card"],
                                 "card: Toggles.java %r vs manifest %r" % (j["card"], m["card"]))
                self.assertEqual(RESTART_MAP[j["restart_const"]], m["restart"],
                                 "restart: Toggles.java %s->%r vs manifest %r"
                                 % (j["restart_const"], RESTART_MAP[j["restart_const"]], m["restart"]))


# --------------------------------------------------------------------------- #
# 5 : GuardHook clear-list
# --------------------------------------------------------------------------- #
class GuardHookTests(unittest.TestCase):
    def test_05a_every_switch_key_cleared_by_guard(self):
        missing = sorted(JSON_SWITCH - GUARD)
        self.assertEqual(missing, [],
                         "switch toggles not zeroed by GuardHook.clearAll(): %s" % missing)

    def test_05b_guard_matches_java_table(self):
        guard_only = sorted(GUARD - set(JAVA))
        java_only = sorted(set(JAVA) - GUARD)
        self.assertEqual(
            (guard_only, java_only), ([], []),
            "GuardHook clear-list must match Toggles.java ALL exactly.\n"
            "  cleared by guard but not in Toggles.java: %s\n"
            "  in Toggles.java but not cleared by guard: %s" % (guard_only, java_only))

    def test_05c_guard_keys_unique(self):
        dupes = sorted({k for k in GUARD_KEYS if GUARD_KEYS.count(k) > 1})
        self.assertEqual(dupes, [], "duplicate key(s) in GuardHook clear-list: %s" % dupes)

    def test_05d_property_prefix_agrees_everywhere(self):
        self.assertEqual(MANIFEST["property_prefix"], JAVA_PREFIX,
                         "property_prefix: toggles.json %r vs Toggles.java %r"
                         % (MANIFEST["property_prefix"], JAVA_PREFIX))
        self.assertEqual(JAVA_PREFIX, GUARD_PREFIX,
                         "PREFIX: Toggles.java %r vs GuardHook %r" % (JAVA_PREFIX, GUARD_PREFIX))


# --------------------------------------------------------------------------- #
# 6-7 : hook rule files
# --------------------------------------------------------------------------- #
class HookRuleTests(unittest.TestCase):
    def test_06a_named_hook_classes_have_java(self):
        self.assertTrue(RULE_CLASSES, "no hook classes parsed from the rule files")
        missing = sorted(RULE_CLASSES - set(HOOK_FILES))
        self.assertEqual(missing, [],
                         "hook class named in a rule with no matching .java under afterlife/java: %s"
                         % missing)

    def test_06b_no_orphan_hook_java(self):
        self.assertTrue(HOOK_FILES, "no *Hook.java files found")
        orphan = sorted(set(HOOK_FILES) - RULE_CLASSES)
        self.assertEqual(orphan, [],
                         "*Hook.java not named by any rule in hooks.txt/apphooks.txt: %s"
                         % orphan)

    def test_07_rule_line_format(self):
        seen = 0
        for p in RULE_FILES:
            for n, s, tk in RULE_LINES[p.name]:
                seen += 1
                with self.subTest(file=p.name, line=n, text=s):
                    verb = tk[0]
                    self.assertIn(verb, VERBS, "line does not start with a known verb")
                    self.assertEqual(len(tk), EXPECTED_TOKENS[verb],
                                     "%s rule should have %d fields, got %d"
                                     % (verb, EXPECTED_TOKENS[verb], len(tk)))
                    if verb in COUNT_VERBS:
                        # documented position: `verb METHOD TARGET N CLASS` -> index 3
                        self.assertRegex(tk[3], r"^\d+$",
                                         "%s rule needs an integer count at field 4" % verb)
                        self.assertGreaterEqual(int(tk[3]), 1,
                                                "%s rule count must be >= 1" % verb)
                    if verb != "open":
                        self.assertTrue(tk[-1].startswith(HOOK_PKG),
                                        "rule must end with a %s* hook class" % HOOK_PKG)
        self.assertGreater(seen, 0, "no rule lines were checked")


if __name__ == "__main__":
    unittest.main(verbosity=2)
