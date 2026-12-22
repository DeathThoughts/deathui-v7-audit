package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import com.deathui.afterlife.Afterlife;

public final class GuardHook {
    private static final String STARTS_KEY = "persist.sys.afterlife.starts";
    private static final int MAX_FAILED = 3;

    private GuardHook() {}

    public static void onBoot(String[] args) {
        int starts = 0;
        try {
            starts = Integer.parseInt(SystemProperties.real$get(STARTS_KEY, "0"));
        } catch (NumberFormatException ignored) {}
        starts++;
        SystemProperties.set(STARTS_KEY, String.valueOf(starts));
        if (starts >= MAX_FAILED) {
            clearAll();
        }
    }

    public static void onBootCompleted() {
        SystemProperties.set(STARTS_KEY, "0");
    }

    public static void onSafeMode() {
        clearAll();
    }

    private static void clearAll() {
        String[] keys = {
            "downgrade", "oldapps", "asks", "dual", "users",
            "screenshots", "quietshots", "hideapps", "hideids",
            "callrec", "callerid", "appsound", "bootsound",
            "hz120", "outdoor", "glass", "noblur", "launcher",
            "fonts", "games", "battery", "netspeed",
            "pif", "keybox", "pifauto", "knox", "hidedev"
        };
        for (String k : keys) {
            try {
                SystemProperties.set("persist.sys.afterlife." + k, "0");
            } catch (Exception ignored) {}
        }
        SystemProperties.set(STARTS_KEY, "0");
    }
}
