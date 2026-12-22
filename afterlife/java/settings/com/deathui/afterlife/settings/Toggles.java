package com.deathui.afterlife.settings;

import android.content.ContentResolver;
import android.content.Context;
import android.os.SystemProperties;
import android.provider.Settings;

/**
 * The Afterlife toggle table, inside the Settings app. Mirrors afterlife/toggles.json (the build
 * checks the two agree). Each row is one switch: which category and card it sits in, the string
 * keys for its title and summary, the lightest restart it needs, and -- for the toggles that are
 * really just an Android setting -- which setting to write alongside the property.
 *
 * Storage is the property persist.sys.afterlife.&lt;key&gt;, which this app (platform-signed,
 * system_app) may set. With a toggle off its property is "0" and the framework hooks return the
 * real value, so a build with everything off matches Beta 1.
 */
public final class Toggles {
    public static final String PREFIX = "persist.sys.afterlife.";

    // restart codes
    public static final int R_NONE = 0, R_APP = 1, R_HOME = 2, R_SYSUI = 3, R_SYSUI_HOME = 4, R_PHONE = 5;

    public static final class T {
        public final String key, cat, card, titleKey, summaryKey, enTitle, enSummary;
        public final int restart;
        public final String setNs, setKey, setOn, setOff; // null unless the switch also writes a setting
        T(String key, String cat, String card, String enTitle, String enSummary, int restart,
          String setNs, String setKey, String setOn, String setOff) {
            this.key = key; this.cat = cat; this.card = card;
            this.titleKey = "afterlife_" + key + "_title";
            this.summaryKey = "afterlife_" + key + "_summary";
            this.enTitle = enTitle; this.enSummary = enSummary;
            this.restart = restart;
            this.setNs = setNs; this.setKey = setKey; this.setOn = setOn; this.setOff = setOff;
        }
    }

    public static final T[] ALL = {
        // apps
        new T("downgrade","apps","install","Install older versions","Put an older version over an app, keeping its data",R_NONE,null,null,null,null),
        new T("oldapps","apps","install","Install old apps","Allow apps built for an older Android",R_NONE,null,null,null,null),
        new T("asks","apps","install","Turn off ASKS","Stop Samsung's unknown-source list",R_NONE,null,null,null,null),
        new T("dual","apps","accounts","Dual Messenger for every app","Clone any app, not only the few on Samsung's list",R_NONE,null,null,null,null),
        new T("users","apps","accounts","Several users","Allow more than one user on this phone",R_PHONE,null,null,null,null),
        // privacy
        new T("screenshots","privacy","prints","Screenshot protected windows","Capture screens that block it",R_NONE,"secure","disable_secure_windows","1","0"),
        new T("quietshots","privacy","prints","Silent screenshots","Don't tell apps a screenshot or recording happened",R_NONE,null,null,null,null),
        new T("hideapps","privacy","hide","Hide apps","Hide chosen apps from other apps",R_NONE,null,null,null,null),
        new T("hideids","privacy","hide","Hide IMEI and serial","Show them as asterisks in Settings",R_NONE,null,null,null,null),
        // calls and sound
        new T("callrec","calls","calls","Call recording","Show the record button in calls",R_APP,null,null,null,null),
        new T("callerid","calls","calls","Unknown-number ID","Name unknown callers",R_APP,null,null,null,null),
        new T("appsound","calls","sound","More separate app sounds","Raise the separate-app-sound limit",R_NONE,null,null,null,null),
        new T("bootsound","calls","sound","Boot sound","Play a sound when the phone starts",R_NONE,null,null,null,null),
        // display
        new T("hz120","display","screen","Hold 120 Hz","Keep the high refresh rate on",R_NONE,"system","min_refresh_rate","120","0"),
        new T("outdoor","display","screen","Outdoor mode","Extra brightness in the sun",R_NONE,"system","display_outdoor_mode","1","0"),
        new T("glass","display","look","Translucent Settings","A see-through Settings background",R_APP,null,null,null,null),
        new T("noblur","display","look","Turn off live blur","Less blur behind panels",R_SYSUI_HOME,null,null,null,null),
        new T("launcher","display","look","Lighter home animation","A simpler app-open animation",R_HOME,null,null,null,null),
        new T("fonts","display","look","Third-party fonts","Use fonts from outside the store",R_APP,null,null,null,null),
        // games, battery, net
        new T("games","games","games","High FPS in games","Report a high-refresh model to games",R_APP,null,null,null,null),
        new T("battery","games","battery","Battery health","Show battery health and cycles",R_APP,null,null,null,null),
        new T("netspeed","games","net","Network speed","Show the live speed in the status bar",R_NONE,"system","network_speed","1","0"),
        // integrity and knox
        new T("pif","integrity","pi","Play Integrity Fix","Pass the basic Play Integrity check",R_APP,null,null,null,null),
        new T("keybox","integrity","pi","Use my keybox","Use a keybox you import (none is shipped)",R_APP,null,null,null,null),
        new T("pifauto","integrity","pi","Step aside for a root module","Turn the fix off when a root module handles it",R_NONE,null,null,null,null),
        new T("knox","integrity","knox","Knox pass","Pass the Knox device-integrity checks",R_PHONE,null,null,null,null),
        new T("hidedev","integrity","knox","Hide developer options","Hide them from chosen apps",R_NONE,null,null,null,null),
    };

    private Toggles() {}

    public static boolean isOn(String key) {
        return "1".equals(SystemProperties.get(PREFIX + key, "0"));
    }

    /** Set the property and, for a setting-backed toggle, the Android setting too. */
    public static void set(Context ctx, T t, boolean on) {
        try { SystemProperties.set(PREFIX + t.key, on ? "1" : "0"); } catch (Exception ignored) {}
        if (t.setNs != null) {
            ContentResolver cr = ctx.getContentResolver();
            String v = on ? t.setOn : t.setOff;
            try {
                if ("secure".equals(t.setNs)) Settings.Secure.putString(cr, t.setKey, v);
                else Settings.System.putString(cr, t.setKey, v);
            } catch (Exception ignored) {}
        }
    }
}
