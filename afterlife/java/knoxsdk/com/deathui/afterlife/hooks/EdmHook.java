package com.deathui.afterlife.hooks;

import android.app.ActivityThread;
import android.app.Application;
import android.content.pm.ApplicationInfo;
import com.deathui.afterlife.Afterlife;
import com.samsung.android.knox.EnterpriseDeviceManager;

/**
 * Knox: report "no Knox SDK" to apps that want to refuse a device with Knox tripped. getAPILevel
 * runs in the calling app's own process, so we answer -1 only for a non-system app and only when
 * the knox toggle is on; system apps and the internal path keep the real level.
 */
public final class EdmHook {
    private EdmHook() {}

    public static int getAPILevel() {
        if (Afterlife.isOn("knox") && isNonSystemApp())
            return -1;
        return EnterpriseDeviceManager.real$getAPILevel();
    }

    private static boolean isNonSystemApp() {
        try {
            Application app = ActivityThread.currentApplication();
            if (app == null) return false;
            ApplicationInfo info = app.getApplicationInfo();
            int sys = ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_UPDATED_SYSTEM_APP;
            return (info.flags & sys) == 0;
        } catch (Throwable t) {
            return false;
        }
    }
}
