package com.deathui.afterlife;

import android.os.SystemProperties;

/**
 * Where every toggle is stored: a system property persist.sys.afterlife.&lt;key&gt;, read through
 * one class so framework.jar, services.jar, knoxsdk.jar and the apps all share the same table.
 * SystemProperties itself is not hooked, so these are plain reads; the value is cached by the
 * platform, so reading it from a hot path is cheap.
 */
public final class Afterlife {
    private static final String PREFIX = "persist.sys.afterlife.";

    private Afterlife() {}

    public static boolean isOn(String key) {
        return "1".equals(SystemProperties.get(PREFIX + key, "0"));
    }

    public static String value(String key) {
        return SystemProperties.get(PREFIX + key, "");
    }
}
