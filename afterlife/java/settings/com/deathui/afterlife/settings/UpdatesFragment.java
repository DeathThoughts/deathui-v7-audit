package com.deathui.afterlife.settings;

import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.SpannableString;
import android.text.format.DateUtils;
import android.text.format.Formatter;
import android.text.style.BulletSpan;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;
import androidx.preference.PreferenceViewHolder;
import androidx.preference.SwitchPreferenceCompat;
import com.android.settings.SettingsPreferenceFragment;
import com.android.settingslib.widget.LayoutPreference;
import com.samsung.android.settings.widget.SecInsetCategoryPreference;
import com.samsung.android.settings.widget.SecRadioButtonPreference;
import java.util.List;
import java.util.Locale;

/**
 * The page for updates: a big card with what is going on and the next step, what is new, the two channels, and the rest.
 * Everything that it shows comes from Updates, which goes on without this page.
 */
public class UpdatesFragment extends SettingsPreferenceFragment implements Updates.Watcher {
    public static final String KEY = "afterlife_updates";
    private static final long OLD_MS = 10 * 60_000L;
    private Updates updates;
    private UpdateCard card;
    private LinearLayout news;
    private Preference newsRow, newsGap, page, takeBack, last;
    private SecRadioButtonPreference stable, experimental;

    @Override
    public int getMetricsCategory() {
        return 0;
    }

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        final Context ctx = requireContext();
        updates = Updates.get(ctx);
        PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(ctx);
        setPreferenceScreen(screen);
        card = new UpdateCard(ctx);
        Preference top = new LayoutPreference(ctx, card);
        top.setSelectable(false);
        top.seslSetRoundedBg(0); // it has its own corners
        screen.addPreference(top);

        screen.addPreference(newsGap = new SecInsetCategoryPreference(ctx));
        news = new LinearLayout(ctx);
        news.setOrientation(LinearLayout.VERTICAL);
        news.setPadding(px(ctx, 18), px(ctx, 16), px(ctx, 18), px(ctx, 18));
        newsRow = new LayoutPreference(ctx, news);
        newsRow.setSelectable(false);
        screen.addPreference(newsRow);

        PreferenceCategory channels = new PreferenceCategory(ctx);
        channels.setTitle(Strings.str(ctx, "afterlife_up_channel", "Update channel"));
        screen.addPreference(channels);
        stable = channel(ctx, channels, Updates.STABLE, Strings.str(ctx, "afterlife_up_stable_text", "For everyday use. Testers had these builds first"));
        experimental = channel(ctx, channels, Updates.EXPERIMENTAL, Strings.str(ctx, "afterlife_up_experimental_text", "The newest things first. Something may break"));

        screen.addPreference(new SecInsetCategoryPreference(ctx));
        SwitchPreferenceCompat daily = new SwitchPreferenceCompat(ctx) {
            @Override public void onBindViewHolder(PreferenceViewHolder row) {
                super.onBindViewHolder(row);
                Art.violet(row.itemView);
            }
        };
        daily.setPersistent(false);
        daily.setTitle(Strings.str(ctx, "afterlife_up_daily", "Look for updates every day"));
        daily.setSummary(Strings.str(ctx, "afterlife_up_daily_text", "A notification tells you about a new build"));
        daily.setChecked(updates.daily());
        daily.setOnPreferenceChangeListener(new Preference.OnPreferenceChangeListener() {
            @Override public boolean onPreferenceChange(Preference pref, Object on) {
                updates.daily(Boolean.TRUE.equals(on));
                UpdateJob.plan(ctx);
                return true;
            }
        });
        screen.addPreference(daily);
        page = row(ctx, screen, Strings.str(ctx, "afterlife_up_page", "Open the download page"), new Runnable() {
            @Override public void run() { openPage(ctx); }
        });
        takeBack = row(ctx, screen, Strings.str(ctx, "afterlife_up_take_back", "Don't install this update"), new Runnable() {
            @Override public void run() { updates.takeBack(); }
        });
        last = row(ctx, screen, Strings.str(ctx, "afterlife_up_last", "Last update"), null);
        onChange();
    }

    @Override
    public void onViewCreated(View view, Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        getListView().addItemDecoration(card.ground());
    }

    @Override
    public void onResume() {
        super.onResume();
        requireActivity().setTitle(UpdateText.name(requireContext()));
        UpdateNews.clear(requireContext());
        updates.watch(this);
        onChange();
        if (looksByItself()) updates.look(null);
    }

    /** Nobody should have to press the button for something that the page can find out alone. */
    private boolean looksByItself() {
        switch (updates.state()) {
            case UNKNOWN: return true;
            case FAILED: return updates.trouble() == Updates.Trouble.OFFLINE || updates.trouble() == Updates.Trouble.NO_ANSWER;
            case NEWEST: case OFFER: return System.currentTimeMillis() - updates.looked() > OLD_MS;
            default: return false;
        }
    }

    @Override
    public void onPause() {
        updates.watch(null);
        // From here on a notification says how far it is.
        if (updates.state() == Updates.State.WORKING || updates.state() == Updates.State.READY) UpdateJob.follow(requireContext());
        super.onPause();
    }

    public static String name(Context ctx) {
        return UpdateText.name(ctx);
    }

    /** For a row that opens this page: how things stand, and a dot when there is something to do. */
    public static void describe(Context ctx, Preference row) {
        Updates now = Updates.get(ctx);
        row.setTitle(UpdateText.name(ctx));
        row.setSummary(now.calls() ? UpdateText.title(ctx, now) : UpdateText.running(ctx));
        row.setDotVisibility(now.calls());
        row.setFragment(UpdatesFragment.class.getName());
    }

    /** Draw everything again from what Updates says. */
    @Override
    public void onChange() {
        Context ctx = getContext();
        if (ctx == null) return;
        showCard(ctx);
        Updates.State state = updates.state();
        updates.tellsNow(); // whoever sees the page needs no notification about it
        boolean offers = state == Updates.State.OFFER, busy = state == Updates.State.WORKING || state == Updates.State.READY;
        List<String> notes = updates.list() == null ? null : updates.list().notes(Locale.getDefault().getLanguage());
        // The running build keeps its news, but an older one of the other channel has none.
        boolean hasNews = notes != null && !notes.isEmpty() && (offers || busy || state == Updates.State.NEWEST && updates.list().build() == Updates.installed());
        newsGap.setVisible(hasNews);
        newsRow.setVisible(hasNews);
        if (hasNews) showNews(ctx, notes);
        stable.setChecked(updates.channel().equals(Updates.STABLE));
        experimental.setChecked(updates.channel().equals(Updates.EXPERIMENTAL));
        stable.setEnabled(!busy);
        experimental.setEnabled(!busy);
        page.setVisible(updates.list() != null && !updates.list().page().isEmpty());
        takeBack.setVisible(state == Updates.State.READY);
        last.setVisible(updates.since() != 0);
        last.setSummary(UpdateText.build(Updates.installed()) + " · " + DateUtils.formatDateTime(ctx, updates.since(), DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_SHOW_YEAR));
    }

    private void showCard(final Context ctx) {
        String title = UpdateText.title(ctx, updates), text = UpdateText.text(ctx, updates);
        switch (updates.state()) {
            case LOOKING:
                card.show(Ghost.Mood.LOOKING, 0, title, text, null, false, null);
                break;
            case NEWEST:
                card.show(Ghost.Mood.HAPPY, 1, title, text, Strings.str(ctx, "afterlife_up_look", "Check for updates"), false, look());
                break;
            case OFFER:
                if (updates.fit() == null) card.show(Ghost.Mood.CALM, 0, title, text, updates.list().page().isEmpty() ? null : Strings.str(ctx, "afterlife_up_page", "Open the download page"), true, new View.OnClickListener() {
                    @Override public void onClick(View view) { openPage(ctx); }
                });
                else card.show(Ghost.Mood.CALM, 0, title, text, Strings.str(ctx, "afterlife_up_install", "Download and install"), true, new View.OnClickListener() {
                    @Override public void onClick(View view) { install(ctx); }
                });
                break;
            case WORKING:
                boolean stops = updates.step() == Updates.Step.DOWNLOADING || updates.step() == Updates.Step.CHECKING;
                card.show(Ghost.Mood.WORKING, updates.part(), title, text, stops ? Strings.str(ctx, "afterlife_up_stop", "Stop") : null, false, new View.OnClickListener() {
                    @Override public void onClick(View view) { updates.stop(); }
                });
                break;
            case READY:
                card.show(Ghost.Mood.HAPPY, 1, title, text, Strings.str(ctx, "afterlife_up_restart", "Restart now"), true, new View.OnClickListener() {
                    @Override public void onClick(View view) { updates.restart(); }
                });
                break;
            case FAILED:
                card.show(Ghost.Mood.DEAD, 0, title, text, Strings.str(ctx, "afterlife_up_again", "Try again"), true, look());
                break;
            default:
                card.show(Ghost.Mood.CALM, 0, title, text, Strings.str(ctx, "afterlife_up_look", "Check for updates"), true, look());
        }
    }

    private View.OnClickListener look() {
        return new View.OnClickListener() {
            @Override public void onClick(View view) { updates.look(null); }
        };
    }

    private void install(final Context ctx) {
        int charge = updates.needsCharge();
        if (updates.cleaning()) {
            say(ctx, Strings.str(ctx, "afterlife_up_t_busy", "Android is still finishing the last update. Try again in a minute."), null, null);
        } else if (charge != 0) {
            say(ctx, String.format(Strings.str(ctx, "afterlife_up_charge", "Charge the phone to %1$s first."), UpdateText.percent(charge / 100f)), null, null);
        } else if (updates.metered()) {
            say(ctx, String.format(Strings.str(ctx, "afterlife_up_metered", "You're on mobile data. The update needs %1$s of it."), Formatter.formatShortFileSize(ctx, updates.fit().size)),
                Strings.str(ctx, "afterlife_up_install", "Download and install"), new Runnable() {
                    @Override public void run() { begin(ctx); }
                });
        } else {
            begin(ctx);
        }
    }

    private void begin(final Context ctx) {
        updates.begin(new Runnable() {
            @Override public void run() {
                if (!updates.watched()) return; // the person has left, and there is no window for the question any more
                say(ctx, Strings.str(ctx, "afterlife_up_root", "Your root is in init_boot, and this update replaces it. To keep root, open your root app before you restart and choose Install to Inactive Slot."),
                    Strings.str(ctx, "afterlife_up_install", "Download and install"), new Runnable() {
                        @Override public void run() { updates.install(); }
                    });
            }
        });
    }

    /** yes: null for something that one can only read. */
    private static void say(Context ctx, String text, String yes, final Runnable then) {
        AlertDialog.Builder box = new AlertDialog.Builder(ctx).setMessage(text);
        if (yes == null) box.setPositiveButton(android.R.string.ok, null);
        else box.setNegativeButton(android.R.string.cancel, null).setPositiveButton(yes, new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface dialog, int which) { then.run(); }
        });
        box.show();
    }

    private void openPage(Context ctx) {
        try {
            ctx.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(updates.list().page())));
        } catch (ActivityNotFoundException e) {
            say(ctx, updates.list().page(), null, null);
        }
    }

    private void showNews(Context ctx, List<String> notes) {
        news.removeAllViews();
        TextView title = words(ctx, 17, android.R.attr.textColorPrimary);
        title.setText(String.format(Strings.str(ctx, "afterlife_up_new", "What's new in %1$s"), UpdateText.build(updates.list().build())));
        news.addView(title);
        for (String note : notes) {
            TextView line = words(ctx, 15, android.R.attr.textColorSecondary);
            SpannableString text = new SpannableString(note);
            text.setSpan(new BulletSpan(px(ctx, 10), Art.VIOLET, px(ctx, 2.5f)), 0, note.length(), 0);
            line.setText(text);
            LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            place.topMargin = px(ctx, 8);
            news.addView(line, place);
        }
    }

    private static TextView words(Context ctx, float size, int color) {
        TextView view = new TextView(ctx);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        TypedValue found = new TypedValue();
        ctx.getTheme().resolveAttribute(color, found, true);
        view.setTextColor(found.resourceId != 0 ? ctx.getColorStateList(found.resourceId).getDefaultColor() : found.data);
        return view;
    }

    private SecRadioButtonPreference channel(Context ctx, PreferenceCategory channels, final String name, String text) {
        SecRadioButtonPreference row = new SecRadioButtonPreference(ctx) {
            @Override public void onBindViewHolder(PreferenceViewHolder row) {
                super.onBindViewHolder(row);
                Art.violet(row.itemView);
            }
        };
        row.setPersistent(false);
        row.setKey("afterlife_up_" + name);
        row.setTitle(UpdateText.channel(ctx, name));
        row.setSummary(text);
        row.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                updates.channel(name); // One UI's radio button does not check itself: onChange() does it
                return true;
            }
        });
        channels.addPreference(row);
        return row;
    }

    private static Preference row(Context ctx, PreferenceScreen screen, String title, final Runnable tap) {
        Preference row = new Preference(ctx);
        row.setTitle(title);
        if (tap == null) row.setSelectable(false);
        else row.setOnPreferenceClickListener(new Preference.OnPreferenceClickListener() {
            @Override public boolean onPreferenceClick(Preference pref) {
                tap.run();
                return true;
            }
        });
        screen.addPreference(row);
        return row;
    }

    private static int px(Context ctx, float dp) {
        return Math.round(dp * ctx.getResources().getDisplayMetrics().density);
    }
}
