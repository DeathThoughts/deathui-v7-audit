package dev.codex.oneuiliveblur;

import android.os.Handler;
import android.os.Looper;
import android.view.View;
import java.lang.ref.WeakReference;

/**
 * The display metrics and capture anchor are the same for rows and tiles in the
 * same traversal. Do not cache across windows, dispatches or drawing times.
 */
final class FrameCache {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final Runnable END = new Runnable() {
        public void run() { clear(); }
    };
    private static WeakReference<View> root = new WeakReference<>(null);
    private static BackdropCapture.Snapshot frame;
    private static long time;
    private static boolean pending;

    static BackdropCapture.Snapshot request(View view) {
        if (view == null || Looper.myLooper() != Looper.getMainLooper()
                || !view.isShown() || view.getWindowVisibility() != View.VISIBLE)
            return BackdropCapture.requestRaw(view);
        View window = view.getRootView();
        if (window == null) return BackdropCapture.requestRaw(view);
        long drawing = window.getDrawingTime();
        if (pending && root.get() == window && time == drawing) return frame;
        BackdropCapture.Snapshot next = BackdropCapture.requestRaw(view);
        if (!pending && !MAIN.post(END)) return next;
        pending = true;
        if (root.get() != window) root = new WeakReference<>(window);
        time = drawing;
        frame = next;
        return next;
    }

    static void clear() {
        frame = null;
        pending = false;
    }
}
