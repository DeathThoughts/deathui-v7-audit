package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import com.android.server.am.ActivityManagerService;

/**
 * Safety net. SystemServer.main calls onBoot before any toggle is read: it counts the start, and
 * once three starts in a row never reach sys.boot_completed, it clears every toggle so the next
 * start is clean. A watcher thread resets the counter the moment boot completes, so a healthy
 * phone never trips it. Entering safe mode clears every toggle at once.
 *
 * The counter lives in a system property, which system_server may set; clearing a toggle is just
 * writing "0" to its property, so recovery needs nothing mounted and no root.
 */
public final class GuardHook {
    private static final String PREFIX = "persist.sys.afterlife.";
    private static final String STARTS_KEY = PREFIX + "starts";
    private static final int MAX_FAILED = 3;

    private GuardHook() {}

    public static void onBoot(String[] args) {
        int starts = 0;
        try {
            starts = Integer.parseInt(SystemProperties.get(STARTS_KEY, "0"));
        } catch (NumberFormatException ignored) {}
        starts++;
        try {
            SystemProperties.set(STARTS_KEY, String.valueOf(starts));
        } catch (Exception ignored) {}
        if (starts >= MAX_FAILED) {
            clearAll();
        }
        startBootWatcher();
    }

    /** Resets the counter once the phone reaches boot-completed, so only starts that never finish count. */
    private static void startBootWatcher() {
        Thread t = new Thread(new Runnable() {
            public void run() {
                for (int i = 0; i < 600; i++) {
                    if ("1".equals(SystemProperties.get("sys.boot_completed", "0"))) {
                        try { SystemProperties.set(STARTS_KEY, "0"); } catch (Exception ignored) {}
                        return;
                    }
                    try { Thread.sleep(1000L); } catch (InterruptedException e) { return; }
                }
            }
        });
        t.setName("afterlife-guard");
        t.setDaemon(true);
        t.start();
    }

    public static void onSafeMode(ActivityManagerService self) {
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
                SystemProperties.set(PREFIX + k, "0");
            } catch (Exception ignored) {}
        }
        try { SystemProperties.set(STARTS_KEY, "0"); } catch (Exception ignored) {}
    }
}
