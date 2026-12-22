package com.deathui.afterlife;

import android.os.SystemProperties;

public final class Afterlife {
    private static final String PREFIX = "persist.sys.afterlife.";

    private Afterlife() {}

    public static boolean isOn(String key) {
        return "1".equals(SystemProperties.real$get(PREFIX + key, "0"));
    }

    public static String value(String key) {
        return SystemProperties.real$get(PREFIX + key, "");
    }
}
