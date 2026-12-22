package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.samsung.android.knox.EnterpriseDeviceManager;

public final class EdmHook {
    private EdmHook() {}

    public static int getAPILevel() {
        if (Afterlife.isOn("knox")) return -1;
        return EnterpriseDeviceManager.real$getAPILevel();
    }

    public static int getAPILevelForInternal() {
        if (Afterlife.isOn("knox")) return -1;
        return EnterpriseDeviceManager.real$getAPILevelForInternal();
    }
}
