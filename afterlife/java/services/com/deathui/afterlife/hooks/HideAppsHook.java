package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.pm.AppsFilterBase;
import com.android.server.pm.snapshot.PackageDataSnapshot;
import com.android.server.pm.pkg.PackageStateInternal;
import java.util.Set;

public final class HideAppsHook {
    private static volatile Set<String> sHidden;

    private HideAppsHook() {}

    public static void setHidden(Set<String> pkgs) {
        sHidden = pkgs;
    }

    public static boolean shouldFilterApplication(
            AppsFilterBase self,
            PackageDataSnapshot snap, int callingUid,
            Object callingSetting,
            PackageStateInternal target, int userId) {
        if (Afterlife.isOn("hideapps")) {
            Set<String> hidden = sHidden;
            if (hidden != null && target != null) {
                String pkg = target.getPackageName();
                if (pkg != null && hidden.contains(pkg)) {
                    if (callingUid >= 10000 && !target.isSystem())
                        return true;
                }
            }
        }
        return self.real$shouldFilterApplication(snap, callingUid, callingSetting, target, userId);
    }
}
