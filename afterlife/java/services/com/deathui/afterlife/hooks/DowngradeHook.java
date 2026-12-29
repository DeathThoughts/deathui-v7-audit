package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.pm.PackageManagerServiceUtils;

/**
 * Install an older version over an app without losing its data. The downgrade toggle allows it for
 * ordinary apps only: APEX modules (INSTALL_APEX, 0x20000) are left to Samsung's rule, because a
 * rolled-back module can break early boot.
 */
public final class DowngradeHook {
    private static final int INSTALL_APEX = 0x20000;

    private DowngradeHook() {}

    public static boolean isDowngradePermitted(int installFlags, boolean isUpdateOwnerDowngrade) {
        if (Afterlife.isOn("downgrade") && (installFlags & INSTALL_APEX) == 0)
            return true;
        return PackageManagerServiceUtils.real$isDowngradePermitted(installFlags, isUpdateOwnerDowngrade);
    }
}
