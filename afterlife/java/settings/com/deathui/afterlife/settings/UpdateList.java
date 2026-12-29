package com.deathui.afterlife.settings;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * The list of one update channel, as it stands on the server: its newest build, what is new in it, and a package for
 * every build and model that can go there. docs/OTA.md describes the format, which a person can write by hand.
 *
 * Nothing in it is trusted. The texts are only shown, and the update engine takes no package without our signature and
 * none that was made for another system.
 */
public final class UpdateList {
    /** A package that turns one build into the build of the list. It brings a start image, so it is for one firmware only. */
    public static final class Fit {
        public final int from;
        public final String model, firmware, address;
        public final long size;
        /** What the engine has to know about the package, each as NAME=VALUE. */
        public final String[] headers;

        private Fit(Map<String, String> parts) {
            from = Integer.parseInt(need(parts, "from"));
            model = need(parts, "model");
            firmware = need(parts, "firmware");
            address = https(need(parts, "url"));
            size = Long.parseLong(need(parts, "size"));
            headers = new String[HEADERS.length];
            for (int i = 0; i < HEADERS.length; i++) headers[i] = HEADERS[i] + "=" + need(parts, HEADERS[i]);
        }
    }

    private static final String FIRST_LINE = "deathui-updates 1";
    private static final String[] HEADERS = {"FILE_HASH", "FILE_SIZE", "METADATA_HASH", "METADATA_SIZE"};

    private final String text;
    private int build;
    private String page = "";
    private final Map<String, List<String>> notes = new HashMap<>();
    private final List<Fit> fits = new ArrayList<>();

    private UpdateList(String text) {
        this.text = text;
    }

    /** Throws IllegalArgumentException for anything that is not a whole list. Words that it does not know are left out. */
    public static UpdateList read(String text) {
        UpdateList list = new UpdateList(text);
        boolean begun = false;
        for (String line : text.split("\n")) {
            line = line.trim();
            if (line.isEmpty() || line.startsWith("#")) continue;
            if (!begun) {
                if (!line.equals(FIRST_LINE)) throw new IllegalArgumentException("not a list that this version knows: " + line);
                begun = true;
                continue;
            }
            String[] words = line.split(" ", 2);
            String rest = words.length == 2 ? words[1].trim() : "";
            switch (words[0]) {
                case "build": list.build = Integer.parseInt(rest); break;
                case "page": list.page = https(rest); break;
                case "note": list.note(rest.split(" ", 2)); break;
                case "package": list.fits.add(new Fit(parts(rest))); break;
            }
        }
        if (list.build <= 0) throw new IllegalArgumentException("no build in the list");
        return list;
    }

    /** What read() takes, to keep the list for later. */
    public String text() { return text; }

    public int build() { return build; }

    /** Where people find the zip and everything else about the build. Empty if the list does not say. */
    public String page() { return page; }

    /** What is new, in this language or in English. */
    public List<String> notes(String language) {
        List<String> found = notes.get(language);
        if (found == null) found = notes.get("en");
        return found == null ? new ArrayList<String>() : found;
    }

    /** The package for this phone, or null if there is none. */
    public Fit fit(int installed, String model, String firmware) {
        for (Fit fit : fits) if (fit.from == installed && fit.model.equals(model) && fit.firmware.equals(firmware)) return fit;
        return null;
    }

    private void note(String[] words) {
        if (words.length < 2) throw new IllegalArgumentException("a note without a text");
        List<String> texts = notes.get(words[0]);
        if (texts == null) notes.put(words[0], texts = new ArrayList<>());
        texts.add(words[1].trim());
    }

    private static Map<String, String> parts(String line) {
        Map<String, String> parts = new HashMap<>();
        for (String word : line.split(" +")) {
            int at = word.indexOf('=');
            if (at < 1) throw new IllegalArgumentException("not a NAME=VALUE: " + word);
            parts.put(word.substring(0, at), word.substring(at + 1));
        }
        return parts;
    }

    private static String need(Map<String, String> parts, String name) {
        String value = parts.get(name);
        if (value == null || value.isEmpty()) throw new IllegalArgumentException("a package without " + name);
        return value;
    }

    private static String https(String address) {
        if (!address.startsWith("https://")) throw new IllegalArgumentException("not a safe address: " + address);
        return address;
    }
}
