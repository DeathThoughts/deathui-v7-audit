package com.deathui.afterlife.hooks;

import android.os.FileUtils;
import java.io.IOException;

/**
 * Tell the kernel whether the phone is locked, in the form that the A55's kernel understands. This is not a switch.
 *
 * <p>Samsung refuses new USB devices while the phone is locked. The donor's system writes that state as a word, and the
 * USB driver of the A55 only takes the number that One UI wrote there before. It refused every word, never left the state
 * of the start, and blocked USB devices (OTG) for as long as the phone was on. The numbers are the ones of the driver.
 * A kernel that knows the words, like the one of LineageOS, gets nothing but the word.
 */
public final class UsbHook {
    private UsbHook() {}

    public static void stringToFile(String file, String state) throws IOException {
        try {
            FileUtils.stringToFile(file, state);
        } catch (IOException refused) {
            String number = number(state);
            if (number == null) throw refused;
            FileUtils.stringToFile(file, number);
        }
    }

    private static String number(String state) {
        switch (state) {
            case "SUNNY_WORK_MODE":
                return "0"; // unlocked: everything works
            case "CLOUDY_WORK_MODE":
                return "1"; // locked, but the block is switched off
            case "RAINY_RESTRICT_MODE":
            case "STORMY_RESTRICT_MODE": // the same with an exception for Android Auto, which the old driver does not have
                return "2"; // locked: no new device
            default:
                return null;
        }
    }
}
