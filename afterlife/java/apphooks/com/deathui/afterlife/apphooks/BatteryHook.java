package com.deathui.afterlife.apphooks;

import android.content.Context;
import com.deathui.afterlife.settings.Toggles;
import com.samsung.android.settings.deviceinfo.batteryinfo.BatteryInfoUtils;

/**
 * Battery health and cycle count. Samsung only offers those pages when
 * BatteryInfoUtils.isAvailableBatteryRegulatory is true, which it is only on EU-regulatory or
 * domestic models. With the "battery" toggle on, report it available; otherwise defer to Samsung.
 * Lives in the same dex as the page, so it reads the toggle through Toggles.
 */
public final class BatteryHook {
    private BatteryHook() {}

    public static boolean isAvailableBatteryRegulatory(Context ctx) {
        if (Toggles.isOn("battery")) return true;
        return BatteryInfoUtils.real$isAvailableBatteryRegulatory(ctx);
    }
}
