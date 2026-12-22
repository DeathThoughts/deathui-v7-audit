package com.deathui.afterlife.hooks;

import android.content.ContentResolver;
import android.os.SystemProperties;
import android.provider.Settings;
import com.deathui.afterlife.Afterlife;

/**
 * Screenshot in a protected (FLAG_SECURE) window. WindowManagerService's settings observer only
 * looks at the "disable_secure_windows" setting when ro.debuggable is true, and otherwise returns
 * at once; on our user build it is false. So:
 *  - getBoolean (the ro.debuggable gate) returns true when the toggle is on, to let the observer run;
 *  - getIntForUser (the "disable_secure_windows" value) returns 1 when the toggle is on.
 * The Afterlife page writes the setting too, so toggling takes effect without a restart. With the
 * toggle off both pass straight through, so a user build keeps protected windows protected.
 */
public final class SecureWindowHook {
    private SecureWindowHook() {}

    public static boolean getBoolean(String key, boolean def) {
        if (Afterlife.isOn("screenshots")) return true;
        return SystemProperties.getBoolean(key, def);
    }

    public static int getIntForUser(ContentResolver cr, String name, int userHandle)
            throws Settings.SettingNotFoundException {
        if (Afterlife.isOn("screenshots")) return 1;
        return Settings.Secure.getIntForUser(cr, name, userHandle);
    }
}
