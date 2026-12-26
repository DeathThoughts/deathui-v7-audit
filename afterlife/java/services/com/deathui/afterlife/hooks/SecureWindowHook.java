package com.deathui.afterlife.hooks;

import android.content.ContentResolver;
import android.os.SystemProperties;
import android.provider.Settings;
import com.deathui.afterlife.Afterlife;

/**
 * Screenshot in a protected (FLAG_SECURE) window. WindowManagerService only looks at the setting
 * disable_secure_windows when ro.debuggable is true, and on our user build it is false. So once the
 * toggle was used:
 *  - getBoolean (the ro.debuggable gate) lets it look, also after the toggle went off: it has to see
 *    that too, or protected windows would stay open to screenshots until the phone restarts;
 *  - getIntForUser (the value of the setting) answers with the toggle.
 * The page changes the setting only to make WindowManagerService look again at once.
 */
public final class SecureWindowHook {
    private SecureWindowHook() {}

    public static boolean getBoolean(String key, boolean def) {
        return !Afterlife.value("screenshots").isEmpty() || SystemProperties.getBoolean(key, def);
    }

    public static int getIntForUser(ContentResolver cr, String name, int userHandle)
            throws Settings.SettingNotFoundException {
        String chosen = Afterlife.value("screenshots");
        if (chosen.isEmpty()) return Settings.Secure.getIntForUser(cr, name, userHandle);
        return "1".equals(chosen) ? 1 : 0;
    }
}
