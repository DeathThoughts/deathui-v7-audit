package com.deathui.afterlife.settings;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import androidx.preference.Preference;
import androidx.preference.PreferenceGroup;

/**
 * The "Apply" row of every Afterlife screen. It says what the changes so far still need, and one press
 * does it for all of them.
 */
final class ApplyRow {
    private final Context ctx;
    private final Preference row;

    ApplyRow(Context context, PreferenceGroup screen) {
        ctx = context;
        row = new Preference(ctx);
        row.setTitle(Strings.str(ctx, "afterlife_apply", "Apply"));
        row.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                if ((Pending.needs() & Toggles.R_PHONE) == 0) apply();
                else ask(ctx, Strings.str(ctx, "afterlife_apply_phone", "Restart the phone"), new Runnable() {
                    @Override public void run() { apply(); }
                });
                return true;
            }
        });
        screen.addPreference(row);
        refresh();
    }

    void refresh() {
        int needs = Pending.needs();
        row.setEnabled(needs != Toggles.R_NONE);
        row.setSummary(says(needs));
    }

    private String says(int needs) {
        if (needs == Toggles.R_NONE) return Strings.str(ctx, "afterlife_apply_none", "Nothing to apply");
        if ((needs & Toggles.R_PHONE) != 0) return Strings.str(ctx, "afterlife_apply_phone", "Restart the phone");
        String apps = Strings.str(ctx, "afterlife_apply_app", "Close the apps that changed");
        String screen = null;
        switch (needs & Toggles.R_SYSUI_HOME) {
            case Toggles.R_HOME:       screen = Strings.str(ctx, "afterlife_apply_home", "Restart the home screen"); break;
            case Toggles.R_SYSUI:      screen = Strings.str(ctx, "afterlife_apply_sysui", "Restart System UI. The screen may blink"); break;
            case Toggles.R_SYSUI_HOME: screen = Strings.str(ctx, "afterlife_apply_sysui_home", "Restart System UI and the home screen. The screen may blink"); break;
        }
        if (screen == null) return apps;
        return (needs & Toggles.R_APP) != 0 ? apps + "\n" + screen : screen;
    }

    private void apply() {
        RestartManager.apply(ctx, Pending.needs(), Pending.apps());
        Pending.clear();
        refresh();
    }

    /** Nobody should lose what they had open because of one wrong tap. */
    static void ask(Context ctx, String title, final Runnable yes) {
        new AlertDialog.Builder(ctx)
            .setTitle(title)
            .setMessage(Strings.str(ctx, "afterlife_ask", "The phone restarts now. Save what you have open first."))
            .setPositiveButton(Strings.str(ctx, "afterlife_ask_yes", "Restart"), new DialogInterface.OnClickListener() {
                @Override public void onClick(DialogInterface dialog, int which) { yes.run(); }
            })
            .setNegativeButton(android.R.string.cancel, null)
            .show();
    }
}
