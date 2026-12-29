package com.deathui.afterlife.settings;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.os.Build;
import android.os.Bundle;
import androidx.preference.Preference;
import androidx.preference.PreferenceScreen;
import com.android.settings.SettingsPreferenceFragment;
import com.samsung.android.settings.widget.SecInsetCategoryPreference;

/**
 * The Afterlife home screen: the banner, the category rows, "Turn everything off", the Apply row and a
 * Restart menu (System UI, home screen, phone, Recovery, Download mode, Fastboot).
 */
public class AfterlifeFragment extends SettingsPreferenceFragment {
    public static final String NAME = "Afterlife", KEY = "top_level_afterlife";
    private static final String[] CATS = {"apps", "privacy", "calls", "display", "games", "integrity"};
    private ApplyRow apply;
    private Preference updates;

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        final Context ctx = requireContext();
        PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(ctx);
        setPreferenceScreen(screen);

        Preference banner = Art.banner(ctx);
        if (banner != null) screen.addPreference(banner);
        Preference header = new Preference(ctx);
        header.setSelectable(false);
        header.setTitle(subtitle(ctx));
        header.setSummary(Build.MODEL + "\n" + Build.DISPLAY);
        screen.addPreference(header);
        updates = new Preference(ctx);
        screen.addPreference(updates);

        screen.addPreference(new SecInsetCategoryPreference(ctx));  // what follows is a card of its own
        for (String id : CATS) {
            Preference row = new Preference(ctx);
            row.setTitle(Strings.cat(ctx, id));
            row.setFragment(AfterlifeCategoryFragment.class.getName());
            row.getExtras().putString("cat", id);
            screen.addPreference(row);
        }

        screen.addPreference(new SecInsetCategoryPreference(ctx));
        Preference offAll = new Preference(ctx);
        offAll.setTitle(Strings.str(ctx, "afterlife_off_all", "Turn everything off"));
        offAll.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                boolean redraw = false;
                for (Toggles.T t : Toggles.ALL) {
                    if (!Toggles.isOn(ctx, t) || !Toggles.set(ctx, t, false)) continue;
                    Pending.flip(t);
                    redraw |= t.redraws;
                }
                apply.refresh();
                if (redraw) requireActivity().recreate();
                return true;
            }
        });
        screen.addPreference(offAll);

        apply = new ApplyRow(ctx, screen);

        Preference restart = new Preference(ctx);
        restart.setTitle(Strings.str(ctx, "afterlife_restart", "Restart…"));
        restart.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                showRestartMenu(ctx);
                return true;
            }
        });
        screen.addPreference(restart);
    }

    public static String subtitle(Context ctx) {
        return Strings.str(ctx, "afterlife_subtitle", "What Samsung buried");
    }

    @Override
    public void onResume() {
        super.onResume();
        requireActivity().setTitle(NAME);
        UpdatesFragment.describe(requireContext(), updates);
        apply.refresh();
    }

    private static void showRestartMenu(final Context ctx) {
        final String[] labels = {
            Strings.str(ctx, "afterlife_r_sysui", "System UI"),
            Strings.str(ctx, "afterlife_r_home", "Home screen"),
            Strings.str(ctx, "afterlife_r_phone", "Phone"),
            Strings.str(ctx, "afterlife_r_recovery", "Recovery"),
            Strings.str(ctx, "afterlife_r_download", "Download mode"),
            Strings.str(ctx, "afterlife_r_fastboot", "Fastboot"),
        };
        final String[] modes = {null, null, null, "recovery", "download", "fastboot"};
        new AlertDialog.Builder(ctx)
            .setTitle(Strings.str(ctx, "afterlife_restart", "Restart…"))
            .setItems(labels, new DialogInterface.OnClickListener() {
                @Override public void onClick(DialogInterface dialog, final int which) {
                    if (which == 0) RestartManager.systemUi(ctx);
                    else if (which == 1) RestartManager.home(ctx);
                    else ApplyRow.ask(ctx, labels[which], new Runnable() {
                        @Override public void run() { RestartManager.phone(ctx, modes[which]); }
                    });
                }
            })
            .setNegativeButton(android.R.string.cancel, null)
            .show();
    }
}
