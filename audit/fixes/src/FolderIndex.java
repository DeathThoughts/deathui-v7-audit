package com.glass.ios26tilt;

import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;

import java.lang.ref.WeakReference;
import java.util.AbstractMap;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.HashMap;

/**
 * RT and its stock update callbacks use Map.get, put and keySet. Keep the old
 * Object[4] interface, but let the icon's attach listener own the decoration.
 * A bare WeakHashMap<View, Object[]> would retain the key via sibling.mParent.
 */
public final class FolderIndex extends AbstractMap<Object, Object> {
    private final WeakHashMap<View, WeakReference<Binding>> index = new WeakHashMap<>();

    private Binding lookup(Object key) {
        WeakReference<Binding> reference = index.get(key);
        return reference == null ? null : reference.get();
    }

    @Override public Object get(Object key) {
        Binding b = lookup(key);
        if (b == null) return null;
        View icon = (View) key;
        if (icon.getParent() != b.parent.get()) {
            b.onViewDetachedFromWindow(icon);
            return null;
        }
        return b.parts;
    }

    @Override public Object put(Object key, Object value) {
        View icon = (View) key;
        Object previous = remove(icon);
        Binding b = new Binding(icon, (Object[]) value);
        icon.addOnAttachStateChangeListener(b);
        index.put(icon, new WeakReference<>(b));
        return previous;
    }

    @Override public Object remove(Object key) {
        Binding b = lookup(key);
        if (b == null) return null;
        b.onViewDetachedFromWindow((View) key);
        return b.parts;
    }

    @Override public Set<Object> keySet() {
        return new java.util.HashSet<Object>(index.keySet());
    }

    @Override public Set<Map.Entry<Object, Object>> entrySet() {
        Map<Object, Object> snapshot = new HashMap<>();
        for (Object k : keySet()) {
            Object v = get(k);
            if (v != null) snapshot.put(k, v);
        }
        return snapshot.entrySet();
    }

    private final class Binding implements View.OnAttachStateChangeListener, Runnable {
        final WeakReference<ViewParent> parent;
        final Object[] parts;

        Binding(View icon, Object[] parts) {
            parent = new WeakReference<>(icon.getParent());
            this.parts = parts;
        }

        @Override public void onViewAttachedToWindow(View icon) {}

        @Override public void onViewDetachedFromWindow(View icon) {
            icon.removeOnAttachStateChangeListener(this);
            if (lookup(icon) == this) index.remove(icon);
            // Defer removal until ViewGroup finishes dispatching detach to its children.
            // Only touch the two old siblings, even if the key has already been rebound.
            new Handler(Looper.getMainLooper()).post(this);
        }

        @Override public void run() {
            for (int i = 0; i < 2; ++i) {
                if (!(parts[i] instanceof View)) continue;
                View sibling = (View) parts[i];
                ViewParent p = sibling.getParent();
                if (p instanceof ViewGroup && p == parent.get()) {
                    try { ((ViewGroup) p).removeView(sibling); }
                    catch (RuntimeException ignored) { /* already leaving the parent */ }
                }
                parts[i] = null;
            }
            parts[3] = null;
        }
    }
}
