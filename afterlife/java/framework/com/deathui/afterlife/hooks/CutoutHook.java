package com.deathui.afterlife.hooks;

import android.graphics.Path;
import android.util.PathParser;

/**
 * The hole of the front camera reaches the edge of the screen again, as up to Android 16. This is not a switch.
 *
 * <p>The A55 describes its hole as "M 0,0 M 0,8.17 a ...". The first move draws nothing: it only stretches the rectangle of
 * the hole up to the edge of the screen. Android 17 forgets a move that another one follows, so the rectangle began 23 pixels
 * too low. System UI makes the window for its black ring around the camera as high as that rectangle, and cut the ring off.
 * A line from a point to itself keeps the point, and draws nothing either.
 */
public final class CutoutHook {
    private static final String EDGE = "M 0,0 ";

    private CutoutHook() {}

    public static Path createPathFromPathData(String shape) {
        if (shape.startsWith(EDGE + "M")) shape = EDGE + "L 0,0 " + shape.substring(EDGE.length());
        return PathParser.createPathFromPathData(shape);
    }
}
