package com.deathui.afterlife.settings;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Icon;

/** The notifications about updates: a new build, how far the installation is, and what came of it. */
final class UpdateNews {
    private static final int ID = 0x0dea74, COLOR = 0xff7c4dff, ICON_PIXELS = 96;
    private static final String QUIET = "afterlife_updates_progress", LOUD = "afterlife_updates";

    /** The text of the notification that is there. */
    private static String shown;

    private UpdateNews() {}

    static void offer(Context ctx, Updates updates) {
        show(ctx, LOUD, UpdateText.title(ctx, updates), Strings.str(ctx, "afterlife_up_news_tap", "Tap to see what's new"), 0);
    }

    static void arrived(Context ctx) {
        show(ctx, LOUD, String.format(Strings.str(ctx, "afterlife_up_arrived", "%1$s is running"), UpdateText.build(Updates.installed())),
            Strings.str(ctx, "afterlife_up_arrived_text", "The update is complete."), 0);
    }

    /** Whether there is more to tell later. While the page is open it says everything itself. */
    static boolean follow(Context ctx, Updates updates) {
        if (updates.watched()) {
            if (shown != null) clear(ctx);
            return updates.state() == Updates.State.WORKING;
        }
        switch (updates.state()) {
            case WORKING:
                String text = UpdateText.text(ctx, updates);
                if (!text.equals(shown)) show(ctx, QUIET, UpdateText.title(ctx, updates), text, Math.round(100 * updates.part()));
                return true;
            case READY:
            case FAILED:
                show(ctx, LOUD, UpdateText.title(ctx, updates), UpdateText.text(ctx, updates), 0);
                return false;
            default:
                clear(ctx);
                return false;
        }
    }

    static void clear(Context ctx) {
        shown = null;
        ctx.getSystemService(NotificationManager.class).cancel(ID);
    }

    /** percent: how far something is. Only the quiet channel shows it. */
    private static void show(Context ctx, String channel, String title, String text, int percent) {
        NotificationManager news = ctx.getSystemService(NotificationManager.class);
        boolean loud = channel.equals(LOUD);
        String name = loud ? Strings.str(ctx, "afterlife_up_news", "DeathUI updates") : Strings.str(ctx, "afterlife_up_progress", "Progress of a DeathUI update");
        news.createNotificationChannel(new NotificationChannel(channel, name, loud ? NotificationManager.IMPORTANCE_DEFAULT : NotificationManager.IMPORTANCE_LOW));
        Notification.Builder made = new Notification.Builder(ctx, channel).setSmallIcon(Icon.createWithBitmap(Ghost.icon(ICON_PIXELS))).setColor(COLOR)
            .setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(page(ctx))
            .setOnlyAlertOnce(!loud).setShowWhen(loud).setAutoCancel(loud).setOngoing(!loud);
        if (!loud) made.setProgress(100, percent, false);
        news.notify(ID, made.build());
        shown = text;
    }

    private static PendingIntent page(Context ctx) {
        Intent page = new Intent().setClassName(ctx, "com.android.settings.SubSettings").setAction(Intent.ACTION_MAIN).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(":settings:show_fragment", UpdatesFragment.class.getName()).putExtra(":settings:show_fragment_title", UpdateText.name(ctx));
        return PendingIntent.getActivity(ctx, ID, page, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }
}
