package com.deathui.afterlife.multisound;

import android.os.SystemProperties;

/**
 * Separate app sound for more apps: the app stops at five. This class lives inside that app, which
 * knows nothing of the Settings page, so it reads the toggle's property itself.
 */
public final class SoundHook {
    private SoundHook() {}

    public static int limit() {
        return "1".equals(SystemProperties.get("persist.sys.afterlife.appsound", "0")) ? 20 : 5;
    }
}
