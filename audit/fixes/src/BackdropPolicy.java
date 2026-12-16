package dev.codex.oneuiliveblur;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

/** Only the backdrop is sampled at this cadence. Animations keep their normal frame rate. */
final class BackdropPolicy {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final long IDLE_MS = 2000;
    private static volatile long movingUntil;
    private static float height;

    private static final Runnable TICK = new Runnable() {
        @Override public void run() { BackdropCapture.liveTick(); }
    };
    private static final Runnable EXPIRE = new Runnable() {
        @Override public void run() {
            if (!GlassEngine.isShadeVisible()) BackdropCapture.forgetCache();
        }
    };

    static void heightChanged(float pixels) {
        if (height != pixels) {
            height = pixels;
            movingUntil = SystemClock.uptimeMillis() + 180;
        }
    }

    static long interval() {
        return SystemClock.uptimeMillis() < movingUntil ? 50 : 250;
    }

    static void opening() {
        movingUntil = SystemClock.uptimeMillis() + 180;
        // A touch-down can be aborted before any visibility callback.
        if (!GlassEngine.isShadeVisible()) expireLater();
    }

    private static void expireLater() {
        MAIN.removeCallbacks(EXPIRE);
        MAIN.postDelayed(EXPIRE, IDLE_MS);
    }

    static void visibility(boolean visible) {
        MAIN.removeCallbacks(TICK);
        MAIN.removeCallbacks(EXPIRE);
        if (visible) MAIN.postDelayed(TICK, interval());
        else expireLater();
    }

    static void complete() {
        // Covers late in-flight captures and other consumers such as the lock screen.
        visibility(GlassEngine.isShadeVisible());
    }

    static void afterTick() {
        // If movement stopped between posting and running a tick, the new throttle
        // may have deferred it. Keep a single idle wake-up for a still-visible shade.
        if (GlassEngine.isShadeVisible()) {
            MAIN.removeCallbacks(TICK);
            MAIN.postDelayed(TICK, 250);
        }
    }
}
