package com.deathui.afterlife.apphooks;

import android.content.Context;
import com.deathui.afterlife.settings.Toggles;
import com.samsung.android.settings.deviceinfo.SecDeviceInfoUtils;

/**
 * IMEI and serial number as asterisks on the pages of Settings that show them, for a screenshot or a
 * screen that others see. Settings also compares them, and it does not show them there: those calls
 * keep the real value.
 */
public final class IdsHook {
    private IdsHook() {}

    /** shown: the caller puts the number on the screen. */
    public static String getImei(Context ctx, int slot, boolean shown) {
        String imei = SecDeviceInfoUtils.real$getImei(ctx, slot, shown);
        return shown ? covered(imei) : imei;
    }

    /** Only called by the two places that show the serial number. */
    public static String getSerialNumber(Context ctx) {
        return covered(SecDeviceInfoUtils.getSerialNumber(ctx));
    }

    private static String covered(String id) {
        // Without a digit it is a word, such as "Unknown".
        if (id == null || !id.matches(".*\\d.*") || !Toggles.isOn("hideids")) return id;
        return id.replaceAll("[0-9A-Za-z]", "*");
    }
}
