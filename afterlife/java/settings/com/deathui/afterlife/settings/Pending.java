package com.deathui.afterlife.settings;

/**
 * The single heaviest restart the toggles have asked for since the last Apply. The category screens
 * raise it as switches change; the main screen reads it for the Apply button and clears it.
 */
public final class Pending {
    public static volatile int restart = Toggles.R_NONE;

    private Pending() {}

    public static void raise(int code) {
        restart = RestartManager.heavier(restart, code);
    }

    public static void clear() {
        restart = Toggles.R_NONE;
    }
}
