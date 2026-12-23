package com.deathui.afterlife.apphooks;

import android.app.Activity;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.ColorDrawable;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.ListView;
import android.widget.ScrollView;
import androidx.core.widget.NestedScrollView;
import androidx.recyclerview.widget.RecyclerView;
import com.deathui.afterlife.settings.Toggles;
import com.samsung.android.settings.core.SecColoredPaddingView;
import com.samsung.android.settings.core.SecSettingsBaseActivity;
import java.util.Collections;
import java.util.Set;
import java.util.WeakHashMap;

/**
 * Translucent Settings: the wallpaper shows behind every Settings screen, under a thin layer of the
 * screen's own background colour. The cards keep their solid colour, so the text stays readable.
 * Which views have to change comes from Dai-doz' UN1CA for Android 17.
 */
public final class GlassHook {
    /** How much of the background colour stays, of 255. */
    private static final int LAYER = 76;
    private static final String[] PARTS = {
        "included_window_inset", "content_parent", "coordinator", "content_layout", "content_frame",
        "main_content", "app_bar", "collapsing_app_bar", "round_corner",
    };
    /** The open screens that were changed. */
    private static final Set<Activity> CHANGED = Collections.newSetFromMap(new WeakHashMap<Activity, Boolean>());

    private GlassHook() {}

    public static void onResume(SecSettingsBaseActivity self) {
        self.real$onResume();
        if (Toggles.isOn("glass")) {
            try {
                CHANGED.add(self);
                apply(self);
            } catch (RuntimeException e) {
                Log.w("Afterlife", "this screen stays as it is", e);
            }
        } else if (CHANGED.remove(self)) {
            self.recreate();
        }
    }

    private static void apply(Activity screen) {
        Resources res = screen.getResources();
        boolean night = (res.getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int id = res.getIdentifier(night ? "sesl_background_color_dark" : "sesl_background_color_light", "color", screen.getPackageName());
        int color = id != 0 ? screen.getColor(id) : night ? Color.BLACK : Color.WHITE;
        color = color & 0xffffff | LAYER << 24;

        Window window = screen.getWindow();
        window.setFormat(PixelFormat.TRANSLUCENT);
        window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WALLPAPER);
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        // One layer for the whole window; everything between it and the cards becomes clear.
        window.setBackgroundDrawable(new ColorDrawable(color));
        clear(window.getDecorView());
        clearOne(screen.findViewById(android.R.id.content));
        for (String part : PARTS) {
            int view = res.getIdentifier(part, "id", screen.getPackageName());
            if (view != 0) clearOne(screen.findViewById(view));
        }
    }

    private static void clear(View view) {
        if (view instanceof RecyclerView || view instanceof NestedScrollView || view instanceof ListView || view instanceof ScrollView
                || view instanceof SecColoredPaddingView) {
            clearOne(view);
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) clear(group.getChildAt(i));
        }
    }

    private static void clearOne(View view) {
        if (view == null) return;
        view.setBackgroundColor(Color.TRANSPARENT);
        if (view instanceof SecColoredPaddingView) {
            ((SecColoredPaddingView) view).paddingColor = Color.TRANSPARENT;
            view.invalidate();
        }
    }
}
