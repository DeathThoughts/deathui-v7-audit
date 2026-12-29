package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.samsung.android.feature.SemFloatingFeature;

/**
 * Two One UI visual features that read SemFloatingFeature flags:
 *  - noblur turns off the live blur flag;
 *  - launcher gives the home screen the animation type of Samsung's lighter phones. The home screen
 *    has its own animations for LowEnd; "Mass" would still use the ones of a flagship. It also draws
 *    icons of 58 dp instead of 63 dp for every type but HighEnd, so the page says that they shrink.
 * Every other flag passes straight through.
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
        if (LAUNCHER_ANIM.equals(key) && Afterlife.isOn("launcher"))
            return "LowEnd";
        return self.real$getString(key);
    }
}
