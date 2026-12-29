package com.deathui.afterlife.settings;

import android.content.Context;
import android.text.format.DateUtils;
import android.text.format.Formatter;
import java.text.NumberFormat;

/** The words for what is going on with an update, on its page and in the notifications. */
final class UpdateText {
    private UpdateText() {}

    /** Samsung's own word for it, which the app has in every language. */
    static String name(Context ctx) {
        int samsungs = ctx.getResources().getIdentifier("sec_software_update_title", "string", ctx.getPackageName());
        return samsungs != 0 ? ctx.getString(samsungs) : "Software update";
    }

    static String percent(float part) {
        return NumberFormat.getPercentInstance().format(part);
    }

    /** The name of a build is the same in every language. */
    static String build(int number) {
        return "BUILD " + number;
    }

    static String channel(Context ctx, String name) {
        return name.equals(Updates.EXPERIMENTAL) ? Strings.str(ctx, "afterlife_up_experimental", "Experimental")
            : Strings.str(ctx, "afterlife_up_stable", "Stable");
    }

    /** What the phone runs now. */
    static String running(Context ctx) {
        return build(Updates.installed()) + " · " + channel(ctx, Updates.experimental() ? Updates.EXPERIMENTAL : Updates.STABLE);
    }

    static String title(Context ctx, Updates now) {
        switch (now.state()) {
            case LOOKING:
                return Strings.str(ctx, "afterlife_up_looking", "Looking for updates…");
            case NEWEST:
                return Strings.str(ctx, "afterlife_up_newest", "You're up to date");
            case OFFER:
                return String.format(now.list().build() < Updates.installed() ? Strings.str(ctx, "afterlife_up_back", "Go back to %1$s")
                    : Strings.str(ctx, "afterlife_up_offer", "%1$s is here"), build(now.list().build()));
            case WORKING:
                return String.format(Strings.str(ctx, "afterlife_up_working", "Installing %1$s"), build(now.doing()));
            case READY:
                return Strings.str(ctx, "afterlife_up_ready", "Restart to finish");
            case FAILED:
                if (now.trouble() == Updates.Trouble.CAME_BACK) return String.format(Strings.str(ctx, "afterlife_up_came_back", "%1$s didn't start"), build(now.doing()));
                if (now.trouble() == Updates.Trouble.OFFLINE) return Strings.str(ctx, "afterlife_up_offline", "No Internet connection");
                return Strings.str(ctx, "afterlife_up_failed", "That didn't work");
            default:
                return String.format(Strings.str(ctx, "afterlife_up_unknown", "You have %1$s"), build(Updates.installed()));
        }
    }

    static String text(Context ctx, Updates now) {
        String channel = channel(ctx, now.channel());
        switch (now.state()) {
            case NEWEST:
                if (now.list().build() < Updates.installed()) return String.format(Strings.str(ctx, "afterlife_up_ahead",
                    "%1$s is newer than anything on the channel %2$s. You'll get the next build."), build(Updates.installed()), channel);
                String when = DateUtils.formatDateTime(ctx, now.looked(), DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_SHOW_TIME | DateUtils.FORMAT_ABBREV_ALL);
                return running(ctx) + "\n" + String.format(Strings.str(ctx, "afterlife_up_looked", "Checked %1$s"), when);
            case OFFER:
                if (now.fit() == null) return String.format(Strings.str(ctx, "afterlife_up_needs_zip",
                    "There's no small update from %1$s. Get the zip and install it in the recovery."), build(Updates.installed()));
                return Formatter.formatShortFileSize(ctx, now.fit().size) + " · " + channel + "\n" + Strings.str(ctx, "afterlife_up_keeps", "Your apps and files stay");
            case WORKING:
                return step(ctx, now) + "\n" + Strings.str(ctx, "afterlife_up_go_on", "You can keep using the phone");
            case READY:
                return String.format(Strings.str(ctx, "afterlife_up_ready_text", "%1$s is installed. The next start takes a little longer."), build(now.doing()));
            case FAILED:
                return trouble(ctx, now);
            default:
                return channel;
        }
    }

    private static String step(Context ctx, Updates now) {
        String step;
        switch (now.step()) {
            case PREPARING: return Strings.str(ctx, "afterlife_up_preparing", "Checking the phone");
            case DOWNLOADING: step = Strings.str(ctx, "afterlife_up_downloading", "Downloading"); break;
            case CHECKING: step = Strings.str(ctx, "afterlife_up_checking", "Checking"); break;
            default: step = Strings.str(ctx, "afterlife_up_finishing", "Finishing");
        }
        return step + " · " + percent((int) (100 * now.part()) / 100f);
    }

    private static String trouble(Context ctx, Updates now) {
        switch (now.trouble()) {
            case OFFLINE:        return Strings.str(ctx, "afterlife_up_t_offline", "Connect to Wi-Fi or mobile data and try again.");
            case NO_ANSWER:      return Strings.str(ctx, "afterlife_up_t_no_answer", "The server has no answer right now. Try again later.");
            case CHANGED_SYSTEM: return Strings.str(ctx, "afterlife_up_t_changed", "Something changed the system partition of this phone, so the update doesn't fit. Get the zip and install it in the recovery.");
            case BROKEN_OFF:     return Strings.str(ctx, "afterlife_up_t_broken_off", "The download broke off. Try again, and it goes on from there.");
            case BAD_PACKAGE:    return Strings.str(ctx, "afterlife_up_t_bad", "The package is damaged or not from DeathUI. Nothing was changed.");
            case NO_ROOM:        return Strings.str(ctx, "afterlife_up_t_no_room", "There is not enough free space. Make some room and try again.");
            case BUSY:           return Strings.str(ctx, "afterlife_up_t_busy", "Android is still finishing the last update. Try again in a minute.");
            case NO_WAY_BACK:    return Strings.str(ctx, "afterlife_up_t_no_way_back", "The phone couldn't prepare its way back to this build, so the update was cancelled. Nothing was changed.");
            case NOT_HERE:       return Strings.str(ctx, "afterlife_up_t_not_here", "Small updates don't work on this phone yet. Get the zip and install it in the recovery.");
            case CAME_BACK:      return String.format(Strings.str(ctx, "afterlife_up_t_came_back", "Your phone went back to %1$s by itself. Your apps and files are fine."), build(Updates.installed()));
            default:             return String.format(Strings.str(ctx, "afterlife_up_t_other", "The update engine ended with error %1$d. Nothing was changed."), now.code());
        }
    }
}
