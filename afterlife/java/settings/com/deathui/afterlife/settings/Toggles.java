package com.deathui.afterlife.settings;

import android.content.ContentResolver;
import android.content.Context;
import android.os.SystemProperties;
import android.provider.Settings;
import android.util.Log;

/**
 * The Afterlife toggle table, inside the Settings app. It mirrors afterlife/toggles.json (the tests
 * check that the two agree). A row is one switch: the category and the card it sits in, its English
 * title and summary, and what has to start again before a change shows.
 *
 * Most switches are a property, persist.sys.afterlife.&lt;key&gt;, which this app (platform-signed,
 * system_app) may set and which the hooks in the framework read. It is empty for a toggle that was
 * never touched, and the hooks then answer like Beta 1. A few switches are just an Android setting.
 */
public final class Toggles {
    public static final String PREFIX = "persist.sys.afterlife.";

    // What has to start again. One bit each, so that several changes add up: 6 is both 2 and 4.
    public static final int R_NONE = 0, R_APP = 1, R_HOME = 2, R_SYSUI = 4, R_SYSUI_HOME = 6, R_PHONE = 8;

    public static final class T {
        public final String key, cat, card;
        private final String enTitle, enSummary;
        public final int restart;
        public boolean missing;
        boolean redraws;
        String[] apps = {};
        private boolean property = true;
        private String space, setting, on, off;

        T(String key, String cat, String card, String enTitle, String enSummary, int restart) {
            this.key = key; this.cat = cat; this.card = card;
            this.enTitle = enTitle; this.enSummary = enSummary;
            this.restart = restart;
        }

        /** The name of its row on the page, by which the search finds it. */
        public String row() { return "afterlife_" + key; }

        public String title(Context ctx) { return Strings.str(ctx, row() + "_title", enTitle); }

        public String summary(Context ctx) { return Strings.str(ctx, row() + "_summary", enSummary); }

        /** The switch is this Android setting and nothing else: Samsung's own page may change it too. */
        T setting(String space, String name, String on, String off) {
            property = false;
            return pokes(space, name, on, off);
        }

        /** A change of this setting makes Android look at the property again, without a restart. */
        T pokes(String space, String name, String on, String off) {
            this.space = space; this.setting = name; this.on = on; this.off = off;
            return this;
        }

        /** The apps that read the toggle only when they start. */
        T closes(String... apps) { this.apps = apps; return this; }

        /** It changes the Settings app itself, so the open screen is drawn again. */
        T redraws() { redraws = true; return this; }

        /** On the page, but nothing in this build reads it. */
        T missing() { missing = true; return this; }
    }

    public static final T[] ALL = {
        // apps
        new T("downgrade","apps","install","Install older versions","Put an older version over an app, keeping its data",R_NONE),
        new T("oldapps","apps","install","Install old apps","Allow apps built for an older Android",R_NONE),
        new T("asks","apps","install","Turn off ASKS","Stop Samsung's unknown-source list",R_NONE),
        new T("dual","apps","accounts","Dual Messenger for every app","Clone any app that you installed. The clones stay when you turn this off",R_NONE),
        new T("users","apps","accounts","Several users","Allow more than one user on this phone",R_PHONE),
        // privacy
        new T("screenshots","privacy","prints","Screenshot protected windows","Capture screens that block it",R_NONE).pokes("secure","disable_secure_windows","1","0"),
        new T("quietshots","privacy","prints","Silent screenshots","Don't tell apps a screenshot or recording happened",R_NONE),
        new T("hideapps","privacy","hide","Hide apps","Hide chosen apps from other apps",R_NONE).missing(),
        new T("hideids","privacy","hide","Hide IMEI and serial","Show them as asterisks in Settings",R_NONE),
        // calls and sound
        new T("callrec","calls","calls","Call recording","Show the record button in calls. Check what the law says where you live",R_APP)
            .closes("com.samsung.android.app.contacts","com.samsung.android.dialer","com.samsung.android.incallui","com.samsung.android.app.telephonyui"),
        new T("callerid","calls","calls","Unknown-number ID","Name unknown callers",R_PHONE),
        new T("appsound","calls","sound","More separate app sounds","Pick up to 20 apps for another speaker, not only 5",R_NONE),
        new T("bootsound","calls","sound","Boot sound","Play a sound when the phone starts, unless it is on silent",R_NONE),
        // display
        new T("hz120","display","screen","Hold 120 Hz","Keep the high refresh rate on",R_NONE).setting("system","min_refresh_rate","120","0"),
        new T("outdoor","display","screen","Outdoor mode","Extra brightness in the sun. It turns itself off after a while",R_NONE).setting("system","display_outdoor_mode","1","0"),
        new T("glass","display","look","Translucent Settings","See your wallpaper behind the Settings screens",R_NONE).redraws(),
        new T("noblur","display","look","Turn off live blur","Less blur behind panels",R_SYSUI_HOME),
        new T("launcher","display","look","Lighter home animation","A simpler app-open animation. The home screen icons get a little smaller",R_HOME),
        new T("fonts","display","look","Third-party fonts","Use fonts from outside the Galaxy Store",R_NONE),
        // games, battery, net
        new T("games","games","games","High FPS in games","Some games see a phone model that they allow more FPS. Online games may not like that",R_NONE),
        new T("battery","games","battery","Battery health","Show battery health and cycles",R_NONE),
        new T("netspeed","games","net","Network speed","Show the live speed in the status bar",R_NONE).setting("system","network_speed","1","0"),
        // integrity and knox
        new T("keybox","integrity","pi","Use my keybox","Use a keybox you import (none is shipped)",R_APP).missing(),
        new T("pifauto","integrity","pi","Step aside for a root module","Turn the fix off when a root module handles it",R_NONE).missing(),
        new T("knox","integrity","knox","Knox pass","Pass the Knox device-integrity checks",R_PHONE),
        new T("hidedev","integrity","knox","Hide developer options","Hide them from chosen apps",R_NONE).missing(),
    };

    private Toggles() {}

    /** For the hooks in this app, whose toggles are all properties. */
    public static boolean isOn(String key) {
        return "1".equals(SystemProperties.get(PREFIX + key, "0"));
    }

    public static boolean isOn(Context ctx, T t) {
        if (t.missing) return false;
        if (t.property) return isOn(t.key);
        // Samsung's own pages may write 120.0 where this one writes 120.
        float off = Float.parseFloat(t.off), on = Float.parseFloat(t.on);
        return Settings.System.getFloat(ctx.getContentResolver(), t.setting, off) == on;
    }

    /** Returns whether the switch really has the new state. */
    public static boolean set(Context ctx, T t, boolean on) {
        try {
            if (t.property) SystemProperties.set(PREFIX + t.key, on ? "1" : "0");
            // Android tells nobody about a setting that gets the value it had, so a poke has to change it.
            if (t.property && t.setting != null) write(ctx, t, on ? t.off : t.on);
            if (t.setting != null) write(ctx, t, on ? t.on : t.off);
        } catch (RuntimeException e) {
            Log.w("Afterlife", t.key + " did not change", e);
        }
        return isOn(ctx, t) == on;
    }

    private static void write(Context ctx, T t, String value) {
        ContentResolver cr = ctx.getContentResolver();
        if ("secure".equals(t.space)) Settings.Secure.putString(cr, t.setting, value);
        else Settings.System.putString(cr, t.setting, value);
    }
}
