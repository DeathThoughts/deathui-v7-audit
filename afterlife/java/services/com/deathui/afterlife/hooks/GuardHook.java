package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import android.util.Log;
import com.android.server.LocalServices;
import com.android.server.SystemServiceManager;
import com.android.server.am.ActivityManagerService;
import com.deathui.afterlife.Afterlife;

/**
 * Safety net. SystemServer.main calls onBoot before any toggle is read, and it counts the start. Android
 * has to come up completely and stay up for a minute before the count goes back to zero. The third start
 * in a row without that turns every toggle off first, so it comes up like Beta 1. Safe mode turns every
 * toggle off at once.
 *
 * Android can also crash and start again without the phone restarting. The property sys.boot_completed
 * keeps its 1 then, so the guard asks this system server's own services instead.
 *
 * Counter and toggles are properties that the system server may set: nothing to mount and no root.
 */
public final class GuardHook {
    private static final String PREFIX = "persist.sys.afterlife.";
    private static final String STARTS_KEY = PREFIX + "starts";
    private static final int LAST_TRY = 3;
    private static final long CALM_MS = 60_000L;

    private GuardHook() {}

    public static void onBoot(String[] args) {
        int starts = SystemProperties.getInt(STARTS_KEY, 0) + 1;
        set(STARTS_KEY, String.valueOf(starts));
        if (starts >= LAST_TRY) clearAll();
        final boolean phoneStarted = !"1".equals(SystemProperties.get("sys.boot_completed"));
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    watch(phoneStarted);
                } catch (Throwable t) {
                    // What a thread of the system server throws restarts Android, and this one runs at every start.
                    Log.w("Afterlife", "the guard stopped early", t);
                }
            }
        }, "afterlife-guard");
        t.setDaemon(true);
        t.start();
    }

    private static void watch(boolean phoneStarted) throws InterruptedException {
        SystemServiceManager services = null;
        while (services == null || !services.isBootCompleted()) {
            Thread.sleep(1000L);
            services = LocalServices.getService(SystemServiceManager.class);
        }
        if (phoneStarted && Afterlife.isOn("bootsound")) BootSound.play();
        Thread.sleep(CALM_MS);
        set(STARTS_KEY, "0");
    }

    public static void onSafeMode(ActivityManagerService self) {
        clearAll();
    }

    private static void clearAll() {
        String[] keys = {
            "downgrade", "oldapps", "asks", "dual", "users",
            "screenshots", "quietshots", "hideapps", "hideids",
            "callrec", "callerid", "appsound", "bootsound",
            "glass", "noblur", "launcher", "fonts",
            "games", "battery",
            "keybox", "pifauto", "knox", "hidedev"
        };
        // One that was never touched stays empty, so it can't look like one that was turned off.
        for (String k : keys) if (!Afterlife.value(k).isEmpty()) set(PREFIX + k, "0");
        set(STARTS_KEY, "0");
    }

    private static void set(String key, String value) {
        try {
            SystemProperties.set(key, value);
        } catch (RuntimeException ignored) {}
    }
}
