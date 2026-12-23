package com.deathui.afterlife.settings;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Outline;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.widget.FrameLayout;
import android.widget.ImageView;
import androidx.preference.Preference;
import com.android.settingslib.widget.LayoutPreference;
import java.io.IOException;
import java.io.InputStream;

/**
 * The pictures of the page. They are plain files in the app's assets, so that Samsung's resource table
 * stays exactly as it is. Without them the page still works.
 */
public final class Art {
    private static final float CORNER_DP = 26;

    private Art() {}

    static Preference banner(Context ctx) {
        Bitmap picture = load(ctx, "banner.png");
        if (picture == null) return null;
        final float corner = CORNER_DP * ctx.getResources().getDisplayMetrics().density;
        ImageView view = new ImageView(ctx);
        view.setImageBitmap(picture);
        view.setAdjustViewBounds(true);
        // As wide as the page and never bigger than the picture, or a phone on its side would show only the banner.
        view.setLayoutParams(new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL));
        view.setContentDescription("DeathUI 9 Revived");
        view.setClipToOutline(true);
        view.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View v, Outline outline) {
                outline.setRoundRect(0, 0, v.getWidth(), v.getHeight(), corner);
            }
        });
        Preference row = new LayoutPreference(ctx, view);
        row.setSelectable(false);
        return row;
    }

    /** The icon of the row in the main Settings screen, size in dp. */
    public static Drawable icon(Context ctx, int size) {
        Bitmap picture = load(ctx, "icon.png");
        if (picture == null) return null;
        int pixels = Math.round(size * ctx.getResources().getDisplayMetrics().density);
        return new BitmapDrawable(ctx.getResources(), Bitmap.createScaledBitmap(picture, pixels, pixels, true));
    }

    private static Bitmap load(Context ctx, String name) {
        try (InputStream file = ctx.getAssets().open("afterlife/" + name)) {
            return BitmapFactory.decodeStream(file);
        } catch (IOException e) {
            Log.w("Afterlife", "no picture", e);
            return null;
        }
    }
}
