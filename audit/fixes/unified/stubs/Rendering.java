package dev.codex.oneuiliveblur;
import android.view.View;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.RectF;
class GlassEngine {
    static boolean isShadeVisible() { return false; }
    static void reloadSettings(Context c) {}
    static void invalidateForCapture() {}
    static void track(View v) {}
    static void untrack(View v) {}
    static void ensure(Context c) {}
    static int headsUpDim() { return 0; }
    static int backdropDim() { return 0; }
}
class BackdropCapture {
    static class Snapshot {}
    static Snapshot requestRaw(View view) { return null; }
    static void liveTick() {}
    static void forgetCache() {}
}
class LiquidGlassRenderer {
    static void drop(View v) {}
    static boolean draw(View v, Canvas c, RectF b, float[] r, boolean p, int tint) { return false; }
}
class SystemUiLiquidGlass {
    static boolean isPressed(View v) { return false; }
    static View nearestNotificationRow(View v) { return null; }
    static boolean isPrimaryNotificationBackground(View row, View v) { return false; }
    static boolean isChildOfCollapsedNotificationGroup(View v) { return false; }
    static boolean isExpandedGroupSummary(View v) { return false; }
    static boolean readBoolean(Object o, String key) { return false; }
}
