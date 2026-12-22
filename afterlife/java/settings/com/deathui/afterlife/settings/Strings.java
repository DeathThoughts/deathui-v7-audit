package com.deathui.afterlife.settings;

import android.content.Context;

/**
 * Looks a string up by name in the app's resources and falls back to English. Until the translated
 * resources are injected, the page shows the English fallbacks; once they are in, the same call
 * returns the localized text with no code change.
 */
public final class Strings {
    private Strings() {}

    public static String str(Context ctx, String key, String fallback) {
        try {
            int id = ctx.getResources().getIdentifier(key, "string", ctx.getPackageName());
            if (id != 0) return ctx.getString(id);
        } catch (Exception ignored) {}
        return fallback;
    }

    public static String cat(Context ctx, String id) {
        switch (id) {
            case "apps":      return str(ctx, "afterlife_cat_apps", "Apps");
            case "privacy":   return str(ctx, "afterlife_cat_privacy", "Privacy");
            case "calls":     return str(ctx, "afterlife_cat_calls", "Calls & sound");
            case "display":   return str(ctx, "afterlife_cat_display", "Display & look");
            case "games":     return str(ctx, "afterlife_cat_games", "Games, battery & network");
            case "integrity": return str(ctx, "afterlife_cat_integrity", "Integrity & Knox");
        }
        return id;
    }

    public static String card(Context ctx, String id) {
        switch (id) {
            case "install":  return str(ctx, "afterlife_card_install", "Installing");
            case "accounts": return str(ctx, "afterlife_card_accounts", "Accounts");
            case "prints":   return str(ctx, "afterlife_card_prints", "Screenshots");
            case "hide":     return str(ctx, "afterlife_card_hide", "Hide");
            case "calls":    return str(ctx, "afterlife_card_calls", "Calls");
            case "sound":    return str(ctx, "afterlife_card_sound", "Sound");
            case "screen":   return str(ctx, "afterlife_card_screen", "Screen");
            case "look":     return str(ctx, "afterlife_card_look", "Look");
            case "games":    return str(ctx, "afterlife_card_games", "Games");
            case "battery":  return str(ctx, "afterlife_card_battery", "Battery");
            case "net":      return str(ctx, "afterlife_card_net", "Network");
            case "pi":       return str(ctx, "afterlife_card_pi", "Play Integrity");
            case "knox":     return str(ctx, "afterlife_card_knox", "Knox & banks");
        }
        return id;
    }
}
