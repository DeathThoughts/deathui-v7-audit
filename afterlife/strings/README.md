# Afterlife page strings

The Afterlife Settings page looks every label up by name and falls back to
English baked into the Java (`Toggles.java`, `Strings.java`,
`AfterlifeFragment.java`). So the page already works with no resources at all.
These files are that resource layer, English first.

## Layout

- `values/strings.xml` — the **English base**. Every string key the page uses,
  with the exact English taken from the Java fallbacks. This is **authoritative**:
  English is the source language, and the base must stay byte-for-byte equal to
  the Java fallbacks. Do not translate in this file.
- `values-<locale>/strings.xml` — one per locale, added later (e.g.
  `values-pt-rBR/strings.xml`, `values-de/strings.xml`). None exist yet.
- `locales.txt` — the locale qualifiers stock Samsung Settings ships, as a record
  of what a full translation must eventually cover. It does **not** gate the
  build; untranslated locales are fine for now (English-first).

## Translating a key

Copy a key from `values/strings.xml` into the matching `values-<locale>/strings.xml`
and translate its text. Keep the `name` identical, keep every placeholder
(`%1$s`, `%d`, …) exactly as the English has them, and translate every value you
add (a value left identical to English counts as untranslated).

### Where the wording comes from (source order)

For each concept, take the term already used, in this order:

1. **Samsung's own Settings** for that locale — where the Afterlife concept maps
   onto a stock Settings string, reuse Samsung's translation so the page reads
   like the rest of the phone. (`locales.txt` lists those locales.)
2. **The UN1CA forks** — where Samsung has no matching string, follow the wording
   the UN1CA projects already settled on.
3. **Ours** — only where neither covers it, translate fresh from the English base.

English stays the fallback: if a locale omits a key, the page shows the English.

## Escaping

`values/strings.xml` is plain XML: `&`, `<`, `>` are escaped as `&amp;`, `&lt;`,
`&gt;`; apostrophes are left literal so the parsed text equals the Java string.
Keep the same convention in translations.

## The gate

`tests/test_afterlife_strings.py` parses the three Java files, derives every key
the page references, and fails the build if the base is missing any key or if its
English drifts from the Java. It also checks each translation for unknown keys,
matching placeholders, and (for non-English locales) that nothing was left in
English. Run it with `python3 -m unittest tests.test_afterlife_strings`.
