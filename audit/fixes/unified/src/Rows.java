package dev.codex.oneuiliveblur;

import android.view.View;
import java.util.WeakHashMap;

/** A recycled row can otherwise keep its per-view RenderNode alive until the shade closes. */
final class Rows {
    private static final WeakHashMap<View,Boolean> watched = new WeakHashMap<>();
    private static final View.OnAttachStateChangeListener listener = new View.OnAttachStateChangeListener() {
        public void onViewAttachedToWindow(View v) {}
        public void onViewDetachedFromWindow(View v) {
            v.removeOnAttachStateChangeListener(this);
            watched.remove(v);
            GlassEngine.untrack(v);
            LiquidGlassRenderer.drop(v);
        }
    };
    static void watch(View view) {
        if (watched.containsKey(view)) return;
        watched.put(view,Boolean.TRUE);
        view.addOnAttachStateChangeListener(listener);
        GlassEngine.track(view);
    }
}
