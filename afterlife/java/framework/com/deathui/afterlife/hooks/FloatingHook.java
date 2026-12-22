package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.samsung.android.feature.SemFloatingFeature;

/**
 * Two One UI visual features that read SemFloatingFeature flags:
 *  - noblur turns off the live blur flag;
 *  - launcher replaces the launcher-animation type with the value the page stored.
 * The guard clears a toggle by writing "0", so an empty or "0" launcher value counts as unset and
 * the real flag is used. Every other flag passes straight through.
 */
public final class FloatingHook {
    private static final String BLUR_FLAG =
        "SEC_FLOATING_FEATURE_GRAPHICS_SUPPORT_3D_SURFACE_TRANSITION_FLAG";
    private static final String LAUNCHER_ANIM =
        "SEC_FLOATING_FEATURE_LAUNCHER_CONFIG_ANIMATION_TYPE";

    private FloatingHook() {}

    public static boolean getBoolean(SemFloatingFeature self, String key) {
        if (BLUR_FLAG.equals(key) && Afterlife.isOn("noblur"))
            return false;
        return self.real$getBoolean(key);
    }

    public static String getString(SemFloatingFeature self, String key) {
        if (LAUNCHER_ANIM.equals(key)) {
            String v = Afterlife.value("launcher");
            if (!v.isEmpty() && !v.equals("0")) return v;
        }
        return self.real$getString(key);
    }
}
