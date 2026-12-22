package com.deathui.afterlife.settings;

import android.content.Context;
import android.os.Bundle;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;
import androidx.preference.SwitchPreferenceCompat;
import com.android.settings.SettingsPreferenceFragment;

/**
 * One category screen of the Afterlife page. Reads the "cat" argument and builds a titled card per
 * group with a switch for each toggle in it, straight from the Toggles table. Flipping a switch
 * writes the property (and its setting, if any) and raises the pending restart.
 */
public class AfterlifeCategoryFragment extends SettingsPreferenceFragment {

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        final Context ctx = requireContext();
        PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(ctx);
        setPreferenceScreen(screen);

        String cat = getArguments() != null ? getArguments().getString("cat", "") : "";
        String lastCard = null;
        PreferenceCategory group = null;

        for (final Toggles.T t : Toggles.ALL) {
            if (!t.cat.equals(cat)) continue;
            if (!t.card.equals(lastCard)) {
                group = new PreferenceCategory(ctx);
                group.setTitle(Strings.card(ctx, t.card));
                screen.addPreference(group);
                lastCard = t.card;
            }
            SwitchPreferenceCompat sw = new SwitchPreferenceCompat(ctx);
            sw.setPersistent(false);
            sw.setKey("afterlife_" + t.key);
            sw.setTitle(Strings.str(ctx, t.titleKey, t.enTitle));
            sw.setSummary(Strings.str(ctx, t.summaryKey, t.enSummary));
            sw.setChecked(Toggles.isOn(t.key));
            sw.setOnPreferenceChangeListener(new Preference.OnPreferenceChangeListener() {
                @Override
                public boolean onPreferenceChange(Preference pref, Object newValue) {
                    boolean on = Boolean.TRUE.equals(newValue);
                    Toggles.set(ctx, t, on);
                    if (t.restart != Toggles.R_NONE) Pending.raise(t.restart);
                    return true;
                }
            });
            group.addPreference(sw);
        }
    }
}
