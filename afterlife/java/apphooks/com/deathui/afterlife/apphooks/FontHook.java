package com.deathui.afterlife.apphooks;

import android.content.Context;
import android.content.pm.PackageManager;
import com.deathui.afterlife.settings.Toggles;
import com.samsung.android.settings.display.SecDisplayUtils;

/**
 * Fonts from anywhere. Settings refuses a font app that neither Samsung nor its store signed. With the
 * toggle on, the only thing left to refuse is a font app that is no longer there, so that Settings
 * still goes back to the default font when one is removed.
 */
public final class FontHook {
    private FontHook() {}

    public static boolean isInvalidFont(Context ctx, String app) {
        boolean invalid = SecDisplayUtils.real$isInvalidFont(ctx, app);
        if (!invalid || ctx == null || app == null || !Toggles.isOn("fonts")) return invalid;
        try {
            ctx.getPackageManager().getPackageInfo(app, 0);
            return false;
        } catch (PackageManager.NameNotFoundException e) {
            return true;
        }
    }
}
