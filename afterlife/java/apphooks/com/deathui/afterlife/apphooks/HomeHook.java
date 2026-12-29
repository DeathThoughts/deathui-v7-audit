package com.deathui.afterlife.apphooks;

import android.content.Context;
import android.os.UserHandle;
import android.util.Log;
import androidx.preference.Preference;
import androidx.preference.PreferenceScreen;
import com.android.settings.homepage.TopLevelSettings;
import com.android.settings.widget.HomepagePreference;
import com.deathui.afterlife.settings.AfterlifeFragment;
import com.deathui.afterlife.settings.Art;
import com.deathui.afterlife.settings.UpdatesFragment;

/**
 * Two rows in the main Settings screen: "Afterlife" in the card of Samsung's "Advanced features" and right below it, and
 * "Software update" in the place of Samsung's own row. Settings builds that screen from a file; this adds the rows before
 * the list is drawn, also when Settings builds the screen again. Both count for the whole phone, so only its owner gets
 * them, and not a second user or a guest.
 */
public final class HomeHook {
    /** "Advanced features" has -40000 and the gap after its card has 0. */
    private static final int ORDER = -30000, UPDATES_ORDER = 320000;
    private static final int ICON_DP = 26;

    private HomeHook() {}

    public static void onCreateAdapter(TopLevelSettings self, PreferenceScreen screen) {
        if (UserHandle.myUserId() != UserHandle.USER_SYSTEM || screen.findPreference(AfterlifeFragment.KEY) != null) return;
        Context ctx = screen.getContext();
        HomepagePreference row = new HomepagePreference(ctx);
        row.setKey(AfterlifeFragment.KEY);
        row.setTitle(AfterlifeFragment.NAME);
        row.setSummary(AfterlifeFragment.subtitle(ctx));
        row.setIcon(Art.icon(ctx, ICON_DP));
        row.setFragment(AfterlifeFragment.class.getName());
        row.setOrder(ORDER);
        screen.addPreference(row);
        try {
            addUpdates(ctx, screen);
        } catch (RuntimeException e) { // the main screen has to open all the same
            Log.w("Afterlife", "no row for updates", e);
        }
    }

    /** The person comes back to the screen. Meanwhile there may be an update, or none any more. */
    public static void onStart(TopLevelSettings self) {
        PreferenceScreen screen = self.getPreferenceScreen();
        Preference row = screen == null ? null : screen.findPreference(UpdatesFragment.KEY);
        if (row != null) UpdatesFragment.describe(row.getContext(), row);
    }

    private static void addUpdates(Context ctx, PreferenceScreen screen) {
        // Samsung's row leads to its own updater, which this ROM does not have. It would only show if somebody installed that.
        Preference samsungs = screen.findPreference("top_level_software_update");
        if (samsungs != null) screen.removePreference(samsungs);
        HomepagePreference row = new HomepagePreference(ctx);
        row.setKey(UpdatesFragment.KEY);
        UpdatesFragment.describe(ctx, row);
        int icon = ctx.getResources().getIdentifier("sec_ic_settings_software_update", "drawable", ctx.getPackageName());
        if (icon != 0) row.setIcon(ctx.getDrawable(icon));
        // The ordinary layout of these rows has no place for the dot.
        int layout = ctx.getResources().getIdentifier("sec_homepage_software_update_preference", "layout", ctx.getPackageName());
        if (layout != 0) row.setLayoutResource(layout);
        row.setOrder(UPDATES_ORDER);
        screen.addPreference(row);
    }
}
