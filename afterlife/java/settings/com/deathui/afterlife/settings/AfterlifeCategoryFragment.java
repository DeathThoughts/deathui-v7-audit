package com.deathui.afterlife.settings;

import android.content.Context;
import android.os.Bundle;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;
import androidx.preference.SwitchPreferenceCompat;
import com.android.settings.SettingsPreferenceFragment;
import com.samsung.android.settings.widget.SecInsetCategoryPreference;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * One category screen of the Afterlife page: a titled card per group, a switch for each toggle of the
 * Toggles table, and the Apply row.
 */
public class AfterlifeCategoryFragment extends SettingsPreferenceFragment {
    private final Map<Toggles.T, SwitchPreferenceCompat> switches = new LinkedHashMap<>();
    private ApplyRow apply;

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        final Context ctx = requireContext();
        PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(ctx);
        setPreferenceScreen(screen);

        String cat = category();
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
            sw.setKey(t.row());
            sw.setTitle(t.title(ctx));
            sw.setSummary(t.missing ? Strings.str(ctx, "afterlife_missing", "Not in this build") : t.summary(ctx));
            sw.setEnabled(!t.missing);
            sw.setOnPreferenceChangeListener(new Preference.OnPreferenceChangeListener() {
                @Override
                public boolean onPreferenceChange(Preference pref, Object newValue) {
                    if (!Toggles.set(ctx, t, Boolean.TRUE.equals(newValue))) return false;
                    Pending.flip(t);
                    apply.refresh();
                    if (t.redraws) requireActivity().recreate();
                    return true;
                }
            });
            group.addPreference(sw);
            switches.put(t, sw);
        }
        screen.addPreference(new SecInsetCategoryPreference(ctx));  // Apply belongs to no card above it
        apply = new ApplyRow(ctx, screen);
    }

    /** The page says it. The search only knows which row it found. */
    private String category() {
        Bundle args = getArguments();
        String cat = args == null ? null : args.getString("cat");
        String row = args == null ? null : args.getString(":settings:fragment_args_key");
        if (cat == null) for (Toggles.T t : Toggles.ALL) if (t.row().equals(row)) cat = t.cat;
        return cat == null ? "" : cat;
    }

    /** Some change elsewhere too: Samsung's own pages have two of them, and Outdoor mode ends by itself. */
    @Override
    public void onResume() {
        super.onResume();
        requireActivity().setTitle(Strings.cat(requireContext(), category()));
        for (Map.Entry<Toggles.T, SwitchPreferenceCompat> e : switches.entrySet()) {
            e.getValue().setChecked(Toggles.isOn(requireContext(), e.getKey()));
        }
        apply.refresh();
    }
}
