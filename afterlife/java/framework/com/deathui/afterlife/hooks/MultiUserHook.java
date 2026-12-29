package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import com.deathui.afterlife.Afterlife;

/**
 * Several users. MultiUserSupportsHelper's class initializer reads ro.build.characteristics once and
 * sets IS_TABLET / DEFAULT_MAX_USERS (8) / DEFAULT_ENABLE_STATUS from whether it contains "tablet".
 * Only that one read is redirected here, so when the toggle is on we report "tablet" to it, and
 * nothing else sees a changed characteristics value.
 */
public final class MultiUserHook {
    private MultiUserHook() {}

    public static String get(String key, String def) {
        if (Afterlife.isOn("users")) return "tablet";
        return SystemProperties.get(key, def);
    }
}
