package com.deathui.afterlife.settings;

import android.app.ActivityManager;
import android.content.Context;
import android.os.PowerManager;

/**
 * Carries out the restarts the page offers. System UI and the home screen are just force-stopped
 * (both come back on their own); the rest are plain reboots. This app is platform-signed, so it
 * holds FORCE_STOP_PACKAGES and REBOOT; nothing here needs root.
 *
 * The page keeps the single heaviest restart that the toggles touched so far, and applies only
 * that one when the user presses Apply, so several toggles cost one restart.
 */
public final class RestartManager {
    private static final String SYSTEMUI = "com.android.systemui";
    private static final String LAUNCHER = "com.sec.android.app.launcher";

    private RestartManager() {}

    /** The heaviest of two restart codes (see Toggles.R_*). */
    public static int heavier(int a, int b) {
        return a >= b ? a : b;
    }

    public static void apply(Context ctx, int code) {
        switch (code) {
            case Toggles.R_NONE:
                return;
            case Toggles.R_APP:
                // the affected app restarts itself next time it is opened; nothing to do now
                return;
            case Toggles.R_HOME:
                forceStop(ctx, LAUNCHER);
                return;
            case Toggles.R_SYSUI:
                forceStop(ctx, SYSTEMUI);
                return;
            case Toggles.R_SYSUI_HOME:
                forceStop(ctx, SYSTEMUI);
                forceStop(ctx, LAUNCHER);
                return;
            case Toggles.R_PHONE:
                reboot(ctx, null);
                return;
            default:
                return;
        }
    }

    public static void forceStop(Context ctx, String pkg) {
        try {
            ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            am.forceStopPackage(pkg);
        } catch (Throwable ignored) {}
    }

    /** reason: null restarts the phone; "recovery", "download" or "fastboot" reboot into that mode. */
    public static void reboot(Context ctx, String reason) {
        try {
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            pm.reboot(reason);
        } catch (Throwable ignored) {}
    }
}
