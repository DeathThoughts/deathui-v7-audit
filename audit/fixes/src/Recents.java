package com.glass.ios26tilt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.graphics.Canvas;
import android.graphics.Picture;
import android.graphics.Rect;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewGroupOverlay;
import android.view.ViewParent;
import android.widget.ImageView;

/** One listener per fly. The module's original layout and crop stay in logical pixels. */
public final class Recents extends AnimatorListenerAdapter {
    private CenterStage$Fly2 fly;

    private Recents(CenterStage$Fly2 fly) { this.fly = fly; }

    public static void watch(Animator animator, CenterStage$Fly2 fly) {
        animator.addListener(new Recents(fly));
    }

    public static Canvas begin(Picture picture, View card, int width, int height) {
        if (width <= 0 || height <= 0 || !card.getGlobalVisibleRect(new Rect())) return null;
        if (RT.fOv == null && RT.fOv2 == null) return null;
        float sx = Math.abs(card.getScaleX()), sy = Math.abs(card.getScaleY());
        ViewParent p = card.getParent();
        while (p instanceof View) {
            View parent = (View) p;
            sx *= Math.abs(parent.getScaleX());
            sy *= Math.abs(parent.getScaleY());
            p = parent.getParent();
        }
        // At most a quarter of the source pixels, and at most 540 x 1170 in either orientation.
        double scale = Math.min(Math.min(sx, sy), Math.min(0.5,
                Math.min(540.0 / Math.min(width, height), 1170.0 / Math.max(width, height))));
        if (!(scale > 0)) return null;
        int w = Math.max(1, (int) (width * scale));
        int h = Math.max(1, (int) (height * scale));
        Canvas canvas = picture.beginRecording(w, h);
        canvas.scale((float) w / width, (float) h / height);
        return canvas;
    }

    @Override public void onAnimationCancel(Animator animator) { finish(animator); }
    @Override public void onAnimationEnd(Animator animator) { finish(animator); }

    private void finish(Animator animator) {
        CenterStage$Fly2 owner = fly;
        if (owner == null) return;
        fly = null;
        animator.removeListener(this);
        if (RT.fObj == owner) {
            release();
        } else if (RT.fObj == null && !owner.done) {
            // Cancelled before the first update.
            restore(owner);
        } else {
            // An old animator must never clear a later fly's state.
            remove(owner.ov, owner.iv);
            remove(owner.ov2, owner.iv2);
            remove(owner.ov, owner.iiv);
        }
    }

    private static void restore(CenterStage$Fly2 owner) {
        if (!owner.done) {
            owner.done = true;
            try { RT.flyIco(owner, 1f); } catch (RuntimeException ignored) {}
            try { RT.dsrF(); } catch (RuntimeException ignored) {}
        }
        remove(owner.ov, owner.iv);
        remove(owner.ov2, owner.iv2);
        remove(owner.ov, owner.iiv);
        show(owner.content);
        show(owner.card);
    }

    /** Also called by RT before replacing an interrupted fly. */
    public static void release() {
        Object owner = RT.fObj;
        ViewGroupOverlay first = RT.fOv, second = RT.fOv2;
        View[] copies = RT.fCp, neighbours = RT.fNb, originals = RT.fOrig, sources = RT.fNo;
        View[] clipped = RT.fClV;
        boolean[] clip = RT.fClB;
        ViewGroup list = RT.fRv;

        // Sever roots before calling back into the view hierarchy.
        RT.fObj = null;
        RT.flyOn = false;
        RT.fOv = RT.fOv2 = null;
        RT.fCp = RT.fNb = RT.fNo = RT.fOrig = RT.fClV = null;
        RT.fClB = null;
        RT.fRv = null;
        RT.fTv = null;
        RT.fDir = RT.fNd = null;
        RT.fOff = RT.fNr = null;

        removeAll(first, second, neighbours);
        removeAll(first, second, copies);
        if (sources != null) for (View v : sources) show(v);
        if (originals != null) for (View v : originals) show(v);
        if (list != null) {
            for (int i = 0; i < list.getChildCount(); i++) {
                try { list.getChildAt(i).setTranslationX(0f); } catch (RuntimeException ignored) {}
            }
        }
        if (clipped != null && clip != null) {
            for (int i = 0; i < Math.min(clipped.length, clip.length); ++i) {
                if (clipped[i] instanceof ViewGroup) {
                    try { ((ViewGroup) clipped[i]).setClipChildren(clip[i]); }
                    catch (RuntimeException ignored) {}
                }
            }
        }
        if (owner instanceof CenterStage$Fly2) restore((CenterStage$Fly2) owner);
    }

    private static void removeAll(ViewGroupOverlay a, ViewGroupOverlay b, View[] views) {
        if (views == null) return;
        for (int i = 0; i < views.length; ++i) remove((i & 1) == 0 ? a : b, views[i]);
    }

    private static void remove(ViewGroupOverlay overlay, View view) {
        if (view == null) return;
        try { if (overlay != null) overlay.remove(view); } catch (RuntimeException ignored) {}
        // A pair may share its bitmap, and the main thumbnail belongs to Samsung.
        // Drop drawable ownership without recycling a buffer another renderer can still use.
        if (view instanceof ImageView) {
            try { ((ImageView) view).setImageDrawable(null); } catch (RuntimeException ignored) {}
        }
    }

    private static void show(View view) {
        if (view != null) {
            try { view.setAlpha(1f); } catch (RuntimeException ignored) {}
        }
    }
}
