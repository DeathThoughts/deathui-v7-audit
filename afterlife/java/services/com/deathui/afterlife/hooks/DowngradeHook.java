package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.pm.PackageManagerServiceUtils;

public final class DowngradeHook {
    private DowngradeHook() {}

    public static boolean isDowngradePermitted(int flags, boolean isUserInitiated) {
        if (Afterlife.isOn("downgrade")) return true;
        return PackageManagerServiceUtils.real$isDowngradePermitted(flags, isUserInitiated);
    }
}
