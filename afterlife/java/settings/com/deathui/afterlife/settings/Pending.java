package com.deathui.afterlife.settings;

import java.util.LinkedHashSet;
import java.util.Set;

/**
 * The toggles that changed since the last Apply and still need something to start again. All of them
 * together cost one restart, the lightest that is enough. Only the page uses this, on its main thread.
 */
final class Pending {
    private static final Set<Toggles.T> CHANGED = new LinkedHashSet<>();

    private Pending() {}

    static void flip(Toggles.T t) {
        if (t.restart == Toggles.R_NONE || CHANGED.add(t)) return;
        // Back to how it was: nothing to do. An app may have started in between, so it is still closed.
        if ((t.restart & Toggles.R_APP) == 0) CHANGED.remove(t);
    }

    /** The R_ bits of everything that has to start again. */
    static int needs() {
        int needs = Toggles.R_NONE;
        for (Toggles.T t : CHANGED) needs |= t.restart;
        return needs;
    }

    static Set<String> apps() {
        Set<String> apps = new LinkedHashSet<>();
        for (Toggles.T t : CHANGED) for (String app : t.apps) apps.add(app);
        return apps;
    }

    static void clear() {
        CHANGED.clear();
    }
}
