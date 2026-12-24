package com.deathui.afterlife.settings;

import android.os.SystemProperties;
import android.util.Log;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * The toggles that changed since the last Apply and still need something to start again. All of them
 * together cost one restart, the lightest that is enough. Only the page uses this, on its main thread.
 *
 * Their keys are also kept in a property, because Android may end the Settings app before the person comes
 * back to press Apply. It is not a persist one, so the phone's restart empties it, and nothing waits then.
 */
final class Pending {
    private static final String WAITING = "sys.afterlife.pending";
    private static Set<Toggles.T> changed;

    private Pending() {}

    static void flip(Toggles.T t) {
        if (t.restart == Toggles.R_NONE) return;
        // Back to how it was: nothing to do. An app may have started in between, so it is still closed.
        if (!changed().add(t) && (t.restart & Toggles.R_APP) == 0) changed().remove(t);
        save();
    }

    /** The R_ bits of everything that has to start again. */
    static int needs() {
        int needs = Toggles.R_NONE;
        for (Toggles.T t : changed()) needs |= t.restart;
        return needs;
    }

    static Set<String> apps() {
        Set<String> apps = new LinkedHashSet<>();
        for (Toggles.T t : changed()) for (String app : t.apps) apps.add(app);
        return apps;
    }

    static void clear() {
        changed().clear();
        save();
    }

    private static Set<Toggles.T> changed() {
        if (changed == null) {
            changed = new LinkedHashSet<>();
            for (String key : SystemProperties.get(WAITING, "").split(",")) {
                for (Toggles.T t : Toggles.ALL) if (t.key.equals(key)) changed.add(t);
            }
        }
        return changed;
    }

    private static void save() {
        StringBuilder keys = new StringBuilder();
        for (Toggles.T t : changed()) keys.append(keys.length() == 0 ? "" : ",").append(t.key);
        try {
            SystemProperties.set(WAITING, keys.toString());
        } catch (RuntimeException e) {
            Log.w("Afterlife", "The Apply row will forget this when Settings closes", e);
        }
    }
}
