package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.StorageManagerService;
import com.android.server.knox.dar.DarManagerService;
import java.security.cert.Certificate;

public final class KnoxHook {
    private KnoxHook() {}

    public static boolean isRootedDevice() {
        if (Afterlife.isOn("knox")) return false;
        return StorageManagerService.real$isRootedDevice();
    }

    public static boolean checkDeviceIntegrity(DarManagerService self, Certificate[] certs) {
        if (Afterlife.isOn("knox")) return true;
        return self.real$checkDeviceIntegrity(certs);
    }

    public static boolean isDeviceRootKeyInstalled(DarManagerService self) {
        if (Afterlife.isOn("knox")) return true;
        return self.real$isDeviceRootKeyInstalled();
    }

    public static boolean isKnoxKeyInstallable(DarManagerService self) {
        if (Afterlife.isOn("knox")) return true;
        return self.real$isKnoxKeyInstallable();
    }
}
