package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.android.server.wm.WindowManagerService;
import android.window.IScreenRecordingCallback;
import java.util.Collections;
import java.util.List;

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
}
