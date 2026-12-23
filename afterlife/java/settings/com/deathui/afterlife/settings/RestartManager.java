package com.deathui.afterlife.settings;

import android.app.ActivityManager;
import android.content.Context;
import android.os.PowerManager;
import android.os.SystemProperties;
import android.util.Log;
import java.util.Set;

/**
 * Carries out the restarts that the page offers. The Settings app is a system app, so nothing here
 * needs root.
 */
final class RestartManager {
    private static final String SYSTEM_UI = "com.android.systemui";
    private static final String HOME = "com.sec.android.app.launcher";

    private RestartManager() {}

    /** needs: the R_ bits. The phone's restart covers everything else. */
    static void apply(Context ctx, int needs, Set<String> apps) {
        if ((needs & Toggles.R_PHONE) != 0) {
            phone(ctx, null);
            return;
        }
        for (String app : apps) close(ctx, app);
        if ((needs & Toggles.R_HOME) != 0) home(ctx);
        if ((needs & Toggles.R_SYSUI) != 0) systemUi(ctx);
    }

    /** It opens again as soon as the person goes to the home screen. */
    static void home(Context ctx) {
        close(ctx, HOME);
    }

    /** Android never force-stops System UI, but it starts it again at once when its process ends. */
    static void systemUi(Context ctx) {
        try {
            ActivityManager.getService().killApplicationProcess(SYSTEM_UI, ctx.getPackageManager().getPackageUid(SYSTEM_UI, 0));
        } catch (Exception e) {
            Log.w("Afterlife", "System UI did not restart", e);
        }
    }

    /** mode: null restarts Android; "recovery", "download" and "fastboot" start that instead. */
    static void phone(Context ctx, String mode) {
        try {
            // This restart is wanted, so it must not count as one that went wrong (see GuardHook).
            SystemProperties.set(Toggles.PREFIX + "starts", "0");
            ctx.getSystemService(PowerManager.class).reboot(mode);
        } catch (RuntimeException e) {
            Log.w("Afterlife", "the phone did not restart", e);
        }
    }

    private static void close(Context ctx, String app) {
        try {
            ctx.getSystemService(ActivityManager.class).forceStopPackage(app);
        } catch (RuntimeException e) {
            Log.w("Afterlife", app + " did not close", e);
        }
    }
}
