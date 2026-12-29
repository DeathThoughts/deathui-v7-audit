package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import com.deathui.afterlife.Afterlife;

/**
 * Turn off Samsung's ASKS unknown-source list. The three methods that enforce it each read
 * ro.build.official.release; those reads are redirected here. When the toggle is on we answer
 * "false" for that one property (so ASKS treats the build as non-official and stops enforcing),
 * and pass every other property straight through.
 */
public final class AsksHook {
    private static final String OFFICIAL = "ro.build.official.release";

    private AsksHook() {}

    public static String get(String key) {
        if (OFFICIAL.equals(key) && Afterlife.isOn("asks")) return "false";
        return SystemProperties.get(key);
    }

    public static String get(String key, String def) {
        if (OFFICIAL.equals(key) && Afterlife.isOn("asks")) return "false";
        return SystemProperties.get(key, def);
    }
}
