package com.deathui.afterlife.settings;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.os.Bundle;
import androidx.preference.Preference;
import androidx.preference.PreferenceScreen;
import com.android.settings.SettingsPreferenceFragment;

/**
 * The Afterlife home screen: a header, the six category rows, "Turn everything off", an Apply
 * button that performs the single lightest restart the toggles asked for, and a Restart menu
 * (System UI, home, phone, Recovery, Download, Fastboot). The banner drawable and the custom
 * header layout are added with the page's resources; until then the header is a plain row.
 */
public class AfterlifeFragment extends SettingsPreferenceFragment {

    private static final String[] CATS = {"apps", "privacy", "calls", "display", "games", "integrity"};
    private Preference applyPref;

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        final Context ctx = requireContext();
        PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(ctx);
        setPreferenceScreen(screen);

        Preference header = new Preference(ctx);
        header.setSelectable(false);
        header.setTitle("DeathUI 9 · Revived");
        header.setSummary(Strings.str(ctx, "afterlife_subtitle", "What Samsung buried"));
        screen.addPreference(header);

        for (final String id : CATS) {
            Preference p = new Preference(ctx);
            p.setTitle(Strings.cat(ctx, id));
            p.setFragment(AfterlifeCategoryFragment.class.getName());
            p.getExtras().putString("cat", id);
            screen.addPreference(p);
        }

        Preference offAll = new Preference(ctx);
        offAll.setTitle(Strings.str(ctx, "afterlife_off_all", "Turn everything off"));
        offAll.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                for (Toggles.T t : Toggles.ALL) Toggles.set(ctx, t, false);
                Pending.raise(Toggles.R_SYSUI_HOME);
                updateApply(ctx);
                return true;
            }
        });
        screen.addPreference(offAll);

        applyPref = new Preference(ctx);
        applyPref.setTitle(Strings.str(ctx, "afterlife_apply", "Apply"));
        applyPref.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                int code = Pending.restart;
                Pending.clear();
                updateApply(ctx);
                RestartManager.apply(ctx, code);
                return true;
            }
        });
        screen.addPreference(applyPref);

        Preference restart = new Preference(ctx);
        restart.setTitle(Strings.str(ctx, "afterlife_restart", "Restart…"));
        restart.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                showRestartMenu(ctx);
                return true;
            }
        });
        screen.addPreference(restart);

        updateApply(ctx);
    }

    @Override
    public void onResume() {
        super.onResume();
        updateApply(requireContext());
    }

    private void updateApply(Context ctx) {
        if (applyPref == null) return;
        String s;
        switch (Pending.restart) {
            case Toggles.R_NONE:        s = Strings.str(ctx, "afterlife_apply_none", "Nothing to apply"); break;
            case Toggles.R_APP:         s = Strings.str(ctx, "afterlife_apply_app", "Reopen the affected app"); break;
            case Toggles.R_HOME:        s = Strings.str(ctx, "afterlife_apply_home", "Restart the home screen"); break;
            case Toggles.R_SYSUI:       s = Strings.str(ctx, "afterlife_apply_sysui", "Restart System UI"); break;
            case Toggles.R_SYSUI_HOME:  s = Strings.str(ctx, "afterlife_apply_sysui_home", "Restart System UI and the home screen"); break;
            case Toggles.R_PHONE:       s = Strings.str(ctx, "afterlife_apply_phone", "Restart the phone"); break;
            default:                    s = ""; break;
        }
        applyPref.setSummary(s);
        applyPref.setEnabled(Pending.restart != Toggles.R_NONE);
    }

    private void showRestartMenu(final Context ctx) {
        final String[] labels = {
            Strings.str(ctx, "afterlife_r_sysui", "System UI"),
            Strings.str(ctx, "afterlife_r_home", "Home screen"),
            Strings.str(ctx, "afterlife_r_phone", "Phone"),
            Strings.str(ctx, "afterlife_r_recovery", "Recovery"),
            Strings.str(ctx, "afterlife_r_download", "Download mode"),
            Strings.str(ctx, "afterlife_r_fastboot", "Fastboot"),
        };
        new AlertDialog.Builder(ctx)
            .setTitle(Strings.str(ctx, "afterlife_restart", "Restart…"))
            .setItems(labels, new DialogInterface.OnClickListener() {
                @Override public void onClick(DialogInterface d, int which) {
                    switch (which) {
                        case 0: RestartManager.forceStop(ctx, "com.android.systemui"); break;
                        case 1: RestartManager.forceStop(ctx, "com.sec.android.app.launcher"); break;
                        case 2: RestartManager.reboot(ctx, null); break;
                        case 3: RestartManager.reboot(ctx, "recovery"); break;
                        case 4: RestartManager.reboot(ctx, "download"); break;
                        case 5: RestartManager.reboot(ctx, "fastboot"); break;
                    }
                }
            })
            .setNegativeButton(android.R.string.cancel, null)
            .show();
    }
}
