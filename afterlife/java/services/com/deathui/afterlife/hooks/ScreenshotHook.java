package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.wm.WindowManagerService;
import com.android.server.wm.ScreenRecordingCallbackController;
import android.util.ArraySet;
import android.window.IScreenRecordingCallback;
import java.util.Collections;
import java.util.List;

/**
 * Don't let an app learn that a screenshot or a screen recording happened. With the quietshots
 * toggle on: no app is told a screenshot was taken, a new screen-recording callback registers as a
 * no-op, and the controller skips delivering recording-state changes. With it off everything runs
 * as Samsung wrote it.
 */
public final class ScreenshotHook {
    private ScreenshotHook() {}

    public static List notifyScreenshotListeners(WindowManagerService self, int displayId) {
        if (Afterlife.isOn("quietshots"))
            return Collections.emptyList();
        return self.real$notifyScreenshotListeners(displayId);
    }

    public static boolean registerScreenRecordingCallback(
            WindowManagerService self, IScreenRecordingCallback cb) {
        if (Afterlife.isOn("quietshots"))
            return false;
        return self.real$registerScreenRecordingCallback(cb);
    }

    public static void dispatchCallbacks(
            ScreenRecordingCallbackController self, ArraySet visibleProjections, boolean z) {
        if (Afterlife.isOn("quietshots"))
            return;
        self.real$dispatchCallbacks(visibleProjections, z);
    }
}
