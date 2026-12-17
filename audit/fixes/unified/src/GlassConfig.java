package dev.codex.oneuiliveblur;

import android.content.Context;
import android.content.ContentResolver;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import dev.codex.glasscenter.Optics;
import dev.codex.glasscenter.Updates;

final class GlassConfig {
    private static volatile Bundle values = new Bundle();
    static int read(String key, int def, int min, int max) {
        return Math.max(min, Math.min(max, values.getInt(key, def)));
    }
    static boolean cards() { return values.getBoolean("cards", true); }
    static void attach(Context context) {
        final Context app = context.getApplicationContext();
        if (app == null) return;
        final ContentResolver resolver = app.getContentResolver();
        final Handler main = new Handler(Looper.getMainLooper());
        try {
            Updates.watch(resolver, Optics.URI, new Runnable() {
                public void run() {
                    try {
                        final Bundle next = resolver.call(Optics.URI, "glass", null, null);
                        if (next == null) return;
                        main.post(new Runnable() {
                            public void run() {
                                values = next;
                                GlassEngine.reloadSettings(app);
                                GlassEngine.invalidateForCapture();
                            }
                        });
                    } catch (RuntimeException error) { Log.w("GlassCenter", "Reading optics", error); }
                }
            });
        } catch (RuntimeException error) { Log.w("GlassCenter", "Watching optics", error); }
    }
}
