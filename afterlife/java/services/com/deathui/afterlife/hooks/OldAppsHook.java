package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.pm.PackageManagerService;

/**
 * Install an app built for an older Android. preparePackage refuses a package whose
 * targetSdkVersion is below PackageManagerService.MIN_INSTALLABLE_TARGET_SDK; that one read is
 * redirected here. When the toggle is on we answer 1 (any target allowed); when off we return the
 * real field, so nothing is baked in.
 */
public final class OldAppsHook {
    private OldAppsHook() {}

    public static int MIN_INSTALLABLE_TARGET_SDK() {
        if (Afterlife.isOn("oldapps")) return 1;
        return PackageManagerService.MIN_INSTALLABLE_TARGET_SDK;
    }
}
