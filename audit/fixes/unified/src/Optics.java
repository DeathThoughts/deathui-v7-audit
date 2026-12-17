package dev.codex.glasscenter;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;

/** Only these numeric controls are exposed by ConfigProvider after its caller check. */
public final class Optics {
    public static final Uri URI = Uri.parse("content://dev.codex.glasscenter.config/glass");
    public static final String PREFIX = "oneui_liquid_glass_";
    public static final String[] KEYS = {"matte", "blur_radius", "live_background_blur", "refraction_height",
        "refraction_amount", "depth", "vibrancy", "dispersion", "highlight", "backdrop_dim", "heads_up_dim",
        "qs_active_tint"};
    public static final int[] DEFAULTS = {42,4,100,24,48,100,150,0,50,8,12,34};
    public static final int[] MAX = {100,32,100,64,96,150,250,100,150,100,100,100};
    public static SharedPreferences prefs(Context c) { return c.getSharedPreferences("glass", 0); }
    public static Bundle snapshot(Context context) {
        SharedPreferences sp = prefs(context);
        Bundle values = new Bundle();
        for (int i = 0; i < KEYS.length; i++) {
            values.putInt(PREFIX + KEYS[i], sp.getInt(KEYS[i], DEFAULTS[i]));
        }
        values.putBoolean("cards", sp.getBoolean("cards", true));
        return values;
    }
    public static void changed(Context c) { c.getContentResolver().notifyChange(URI, null, false); }
    private Optics() {}
}
