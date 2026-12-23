package com.deathui.afterlife.apphooks;

import android.content.Context;
import android.os.UserHandle;
import androidx.preference.PreferenceScreen;
import com.android.settings.homepage.TopLevelSettings;
import com.android.settings.widget.HomepagePreference;
import com.deathui.afterlife.settings.AfterlifeFragment;
import com.deathui.afterlife.settings.Art;

/**
 * The "Afterlife" row in the main Settings screen, in the card of Samsung's "Advanced features" and
 * right below it. Settings builds that screen from a file; this adds the row before the list is drawn,
 * also when Settings builds the screen again. The switches count for the whole phone, so only its owner
 * gets the page, and not a second user or a guest.
 */
public final class HomeHook {
    /** "Advanced features" has -40000 and the gap after its card has 0. */
    private static final int ORDER = -30000;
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
    }
}
