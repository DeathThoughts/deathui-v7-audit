package com.deathui.afterlife.hooks;

import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.os.Binder;
import android.util.Log;
import com.android.server.DualAppManagerService;
import com.deathui.afterlife.Afterlife;
import com.samsung.android.app.SemDualAppManager;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Dual Messenger for every app. The system server hands out the list of the apps that may be cloned.
 * Dual Messenger shows the list, and every time the phone starts it deletes the clones that are not on
 * it, with their data. So a clone must never fall off the list because of this toggle:
 *  - never used: Samsung's list, unchanged;
 *  - on: Samsung's list, the clones there are, and every app with an icon that the person installed;
 *  - off again, also by the guard: Samsung's list and the clones there are.
 */
public final class DualHook {
    /** An app says with this that it must not run for a second user. */
    private static final String OWNER_ONLY = "com.samsung.android.multiuser.install_only_owner";

    private DualHook() {}

    public static String[] getAllWhitelistedPackages(DualAppManagerService self) {
        String[] samsung = self.real$getAllWhitelistedPackages();
        String chosen = Afterlife.value("dual");
        if (chosen.isEmpty()) return samsung;
        // There is no list yet early in the start; whoever asks then falls back to the fixed one.
        if (samsung == null) samsung = SemDualAppManager.DUAL_APP_WHITELIST_PACKAGES;
        Set<String> apps = new LinkedHashSet<>(Arrays.asList(samsung));
        long caller = Binder.clearCallingIdentity();
        try {
            PackageManager pm = DualAppManagerService.mContext.getPackageManager();
            int clones = SemDualAppManager.getDualAppProfileId();
            if (SemDualAppManager.isDualAppId(clones)) {
                for (ApplicationInfo app : pm.getInstalledApplicationsAsUser(0, clones)) {
                    if (byThePerson(app)) apps.add(app.packageName);
                }
            }
            if ("1".equals(chosen)) {
                Intent icon = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
                int person = DualAppManagerService.getMainUserId();
                for (ResolveInfo found : pm.queryIntentActivitiesAsUser(icon, PackageManager.GET_META_DATA, person)) {
                    ApplicationInfo app = found.activityInfo.applicationInfo;
                    boolean ownerOnly = app.metaData != null && app.metaData.getBoolean(OWNER_ONLY);
                    if (byThePerson(app) && !ownerOnly) apps.add(app.packageName);
                }
            }
        } catch (RuntimeException e) {
            Log.w("Afterlife", "the list for Dual Messenger may be incomplete", e);
        } finally {
            Binder.restoreCallingIdentity(caller);
        }
        return apps.toArray(new String[0]);
    }

    private static boolean byThePerson(ApplicationInfo app) {
        return (app.flags & (ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_UPDATED_SYSTEM_APP)) == 0;
    }
}
