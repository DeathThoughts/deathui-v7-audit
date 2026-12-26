"""Lock the Afterlife toggle manifest and the Java / rule files in step.

afterlife/toggles.json is the single source of truth for the Afterlife Settings
page.  This suite checks that the code that must mirror it never drifts from it:

  * afterlife/java/.../settings/Toggles.java   -- the ALL[] table the page builds
  * afterlife/java/.../hooks/GuardHook.java    -- the boot guard's clear-list
  * afterlife/hooks.txt, afterlife/apphooks.txt -- the hook rules + their classes
  * every hook class                           -- which toggles the code really reads

Toggles.java holds every toggle that has a state: a persist.sys.afterlife.<key>
property, or (where == "settings") an Android setting and nothing else.  Only the
two pure page controls, `pifapps` and `pifupdate`, are not in it.  The guard
clears the properties; an Android setting is not its business.

A switch whose code does not exist (implemented: false) is marked .missing() in
Toggles.java and stays greyed out on the page.  A switch that is not marked has
to be read by a hook: no switch on the page may pretend to do something.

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


def _has_state(t):
    """A toggle has a state, so Toggles.java tracks it, unless it is a *pure page
    control*: a non-switch control that also lives on the page."""
    return t["type"] == "switch" or t["where"] != "page"


JSON_SWITCH = {t["key"] for t in TOGGLES if t["type"] == "switch"}
JSON_STATE = {t["key"] for t in TOGGLES if _has_state(t)}
JSON_PAGE_ONLY = {t["key"] for t in TOGGLES} - JSON_STATE
JSON_SETTING = {t["key"] for t in TOGGLES if t["where"] == "settings"}
JSON_PROPERTY = JSON_STATE - JSON_SETTING
JSON_WRITTEN = {t["key"] for t in TOGGLES if t["implemented"]}


# --------------------------------------------------------------------------- #
# Toggles.java  (parse the ALL[] table of `new T(...)` rows)
# --------------------------------------------------------------------------- #
def _t_rows(text):
    """The raw argument string of each `new T( ... )` and what follows it up to
    the next row, respecting string literals so that commas/parens inside a title
    or summary don't split a row (e.g. keybox's `... (none is shipped)`)."""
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
        end = re.search(r"new\s+T\s*\(", text[j:])
        rows.append((text[start:j - 1], text[j:j + end.start()] if end else text[j:]))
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
# new T(key, cat, card, enTitle, enSummary, RESTART).setting(...).closes(...).missing()
JAVA_ROWS = [(_split_args(args), chain) for args, chain in _t_rows(_ALL_BLOCK)]
EXTRAS = {"setting", "pokes", "closes", "redraws", "missing"}
JAVA = {}
for _a, _chain in JAVA_ROWS:
    if len(_a) >= 6:
        JAVA[_unquote(_a[0])] = {
            "cat": _unquote(_a[1]),
            "card": _unquote(_a[2]),
            "restart_const": _a[5].strip(),
            "extras": {m: [_unquote(x) for x in _split_args(args)]
                       for m, args in re.findall(r"\.(\w+)\(([^)]*)\)", _chain)},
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
VERBS = {"take", "call", "read", "const", "start", "open"}
# token count per verb, from the format doc at the top of hooks.txt:
#   take  METHOD               CLASS         -> 3
#   call  METHOD  CALLED  N    CLASS         -> 5
#   read  METHOD  FIELD   N    CLASS         -> 5
#   const METHOD  NUMBER  N    CLASS.name    -> 5
#   start METHOD               CLASS.name    -> 3
#   open  CLASS or MEMBER                    -> 2
EXPECTED_TOKENS = {"take": 3, "call": 5, "read": 5, "const": 5, "start": 3, "open": 2}
COUNT_VERBS = {"call", "read", "const"}  # carry an integer N at token index 3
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

# Which toggles the code in the image asks for: everything but the page itself.
READS = {}
for _p in sorted((AF / "java").rglob("*.java")):
    if _p.is_relative_to(AF / "java/settings"):
        continue
    for _k in re.findall(r'(?:\b(?:isOn|value)\("|"persist\.sys\.afterlife\.)([a-z0-9]+)"', _p.read_text()):
        READS.setdefault(_k, set()).add(_p.stem)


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
        for a, _chain in JAVA_ROWS:
            with self.subTest(row=a[:1]):
                self.assertEqual(len(a), 6,
                                 "new T(...) should have 6 args, got %d: %s" % (len(a), a))
                self.assertLessEqual(set(JAVA[_unquote(a[0])]["extras"]), EXTRAS)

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

    def test_03c_java_table_equals_toggles_with_a_state(self):
        java_only = sorted(set(JAVA) - JSON_STATE)
        json_only = sorted(JSON_STATE - set(JAVA))
        self.assertEqual(
            (java_only, json_only), ([], []),
            "Toggles.java ALL must equal the manifest's toggles that have a state "
            "(type=='switch' OR where!='page').\n"
            "  in Toggles.java but without a state in the manifest: %s\n"
            "  with a state in the manifest but missing from Toggles.java: %s\n"
            "  (pure page controls, correctly excluded: %s)"
            % (java_only, json_only, sorted(JSON_PAGE_ONLY)))

    def test_03d_a_plain_setting_is_marked_as_one(self):
        self.assertEqual({k for k, j in JAVA.items() if "setting" in j["extras"]}, JSON_SETTING)
        for k, j in JAVA.items():
            for extra in ("setting", "pokes"):
                if extra in j["extras"]:
                    with self.subTest(key=k):
                        space, name, on, off = j["extras"][extra]
                        # isOn reads a plain setting back from the system table only
                        self.assertIn(space, ("system",) if extra == "setting" else ("system", "secure"))
                        self.assertTrue(name)
                        self.assertNotEqual(float(on), float(off))

    def test_03e_what_is_not_written_is_greyed_out(self):
        self.assertEqual({k for k, j in JAVA.items() if "missing" in j["extras"]}, JSON_STATE - JSON_WRITTEN)

    def test_03f_closing_an_app_needs_its_name(self):
        for k, j in JAVA.items():
            with self.subTest(key=k):
                closes = j["extras"].get("closes", [])
                if j["restart_const"] == "R_APP" and "missing" not in j["extras"]:
                    self.assertTrue(closes, "Apply would do nothing")
                else:
                    self.assertEqual(closes, [], "Apply never closes these")
                for app in closes:
                    self.assertRegex(app, r"^[a-z0-9]+(\.[a-z0-9]+)+$")

    def test_03g_what_waits_fits_into_its_property(self):
        """Pending.java keeps the keys that wait for Apply in one property. Android refuses a value of more
        than 91 bytes, and the page would forget them when Settings closes."""
        waits = [k for k, j in JAVA.items() if j["restart_const"] != "R_NONE" and "missing" not in j["extras"]]
        self.assertTrue(waits)
        self.assertLessEqual(len(",".join(waits)), 91)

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
    def test_05a_guard_clears_every_property_and_nothing_else(self):
        guard_only = sorted(GUARD - JSON_PROPERTY)
        json_only = sorted(JSON_PROPERTY - GUARD)
        self.assertEqual(
            (guard_only, json_only), ([], []),
            "GuardHook.clearAll() must clear every toggle that is a property.\n"
            "  cleared by the guard but no property: %s\n"
            "  a property that the guard leaves on: %s" % (guard_only, json_only))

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
# The code behind the switches
# --------------------------------------------------------------------------- #
class HooksReadTogglesTests(unittest.TestCase):
    def test_every_switch_on_the_page_does_something(self):
        written = JSON_PROPERTY & JSON_WRITTEN
        self.assertEqual(sorted(written - set(READS)), [], "no hook asks for these toggles")

    def test_no_hook_asks_for_something_else(self):
        self.assertEqual(sorted(set(READS) - (JSON_PROPERTY & JSON_WRITTEN)), [],
                         "a hook asks for a toggle that toggles.json does not have, or calls unwritten")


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
