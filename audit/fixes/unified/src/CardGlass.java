package dev.codex.oneuiliveblur;

import android.graphics.Canvas;
import android.graphics.RectF;
import android.os.Looper;
import android.util.Log;
import android.view.View;
import com.monotonnoe.oneglass.engine.LockNotifications;
import de.robv.android.xposed.XC_MethodHook.MethodHookParam;
import dev.codex.glasscenter.Entry;
import dev.codex.iosnotifications.IosCards;
import dev.codex.iosnotifications.Module;

/** Reuse the existing notification onDraw callback. Never hide a card on a capture miss. */
public final class CardGlass {
    private static final String DONE = "glasscenter.drawn";
    private static final RectF bounds = new RectF();
    private static boolean logged;

    public static void before(MethodHookParam p) {
        if (!Entry.cardsReady || Looper.myLooper() != Looper.getMainLooper()) return;
        try {
            if (!(p.thisObject instanceof View) || p.args == null || p.args.length != 1
                    || !(p.args[0] instanceof Canvas)) return;
            View v = (View) p.thisObject;
            Canvas canvas = (Canvas) p.args[0];
            if (!canvas.isHardwareAccelerated() || !GlassEngine.isShadeVisible()
                    || !v.isShown() || v.getAlpha() <= 0 || v.getWindowVisibility() != View.VISIBLE
                    || LockNotifications.locked(v.getContext()) || !IosCards.isCardBackground(v)) return;
            GlassEngine.ensure(v.getContext());
            if (!GlassConfig.cards()) return;
            View row = SystemUiLiquidGlass.nearestNotificationRow(v);
            if (row == null || !SystemUiLiquidGlass.isPrimaryNotificationBackground(row, v)
                    || SystemUiLiquidGlass.isExpandedGroupSummary(row)
                    || SystemUiLiquidGlass.isChildOfCollapsedNotificationGroup(row)
                    || SystemUiLiquidGlass.readBoolean(row, "mOnKeyguard")
                    || SystemUiLiquidGlass.readBoolean(v, "mExpandAnimationRunning")) return;
            int alpha = Module.integer(v, "mDrawableAlpha");
            if (alpha < 255) return; // let Samsung handle animated fades
            int width = Module.integer(v, "mActualWidth");
            int height = Module.integer(v, "mActualHeight");
            if (width <= 0) width = v.getWidth();
            if (height <= 0) height = v.getHeight();
            if (width < 3 || height < 3 || width > v.getWidth()) return;
            int top = Math.max(0, Module.integer(v, "mClipTopAmount"));
            int bottom = height - Math.max(0, Module.integer(v, "mClipBottomAmount"));
            float[] radii = (float[]) Module.field(v, "mCornerRadii");
            if (top >= bottom || radii == null || radii.length < 8) return;
            int left = (v.getWidth() - width) / 2;
            bounds.set(left, 0, left + width, height);
            Rows.watch(v);
            int save = canvas.save();
            boolean success;
            try {
                if (!canvas.clipRect(left, top, left + width, bottom)) return;
                int dim = SystemUiLiquidGlass.readBoolean(v, "mHeadsUp") ?
                        GlassEngine.headsUpDim() : GlassEngine.backdropDim();
                success = LiquidGlassRenderer.draw(v, canvas, bounds, radii,
                        SystemUiLiquidGlass.isPressed(v), (dim * 255 / 100) << 24);
            } finally { canvas.restoreToCount(save); }
            if (success) {
                p.setObjectExtra(DONE, Boolean.TRUE);
                p.setResult(null);
            }
        } catch (Throwable error) {
            if (!logged) {
                logged = true;
                Log.w("GlassCenter", "Keeping the original notification background", error);
            }
        }
    }
    public static boolean drawn(MethodHookParam p) {
        return Entry.cardsReady && Boolean.TRUE.equals(p.getObjectExtra(DONE));
    }
}
