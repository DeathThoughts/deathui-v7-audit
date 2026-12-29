package com.deathui.afterlife.settings;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.recyclerview.widget.RecyclerView;

/** The big dark card at the top of the updates page: the ghost, what is going on, and a button for the next step. */
final class UpdateCard extends LinearLayout {
    private static final int BLACK = 0xff07040d, TITLE = 0xfff6f0ff, TEXT = 0xffcdbdf0;
    private static final int[] BRIGHT = {0xff6d35e0, 0xff9b5cff};
    private static final int QUIET = 0x2bffffff;
    private static final float CORNER = 26, BUTTON = 46;

    private final float unit;
    private final Ghost ghost;
    private final TextView title, text, button;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Bitmap mist;

    UpdateCard(Context ctx) {
        super(ctx);
        unit = ctx.getResources().getDisplayMetrics().density;
        paint.setColor(BLACK);
        mist = Art.load(ctx, "mist.webp");
        setWillNotDraw(false);
        setOrientation(VERTICAL);
        setGravity(Gravity.CENTER_HORIZONTAL);
        setPadding(px(24), px(30), px(24), px(26));
        addView(ghost = new Ghost(ctx), row(0));
        addView(title = line(ctx, 25, 700, TITLE), row(18));
        addView(text = line(ctx, 15, 400, TEXT), row(6));
        text.setMinLines(2); // so that the card keeps its height from one step to the next
        button = line(ctx, 16, 600, Color.WHITE);
        button.setGravity(Gravity.CENTER);
        button.setMinWidth(px(200));
        button.setMinHeight(px(BUTTON));
        button.setPadding(px(28), px(8), px(28), px(8));
        button.setAccessibilityDelegate(new AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View host, android.view.accessibility.AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(host, info);
                info.setClassName(android.widget.Button.class.getName());
            }
        });
        addView(button, row(22));
        title.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);
    }

    /** label: null for no button. bright: it is the thing to do next, and not just something that one can do. */
    void show(Ghost.Mood mood, float part, String newTitle, String newText, String label, boolean bright, OnClickListener press) {
        ghost.show(mood, part);
        put(title, newTitle);
        put(text, newText);
        put(button, label);
        button.setOnClickListener(press);
        GradientDrawable shape = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, bright ? BRIGHT : new int[] {QUIET, QUIET});
        shape.setCornerRadius(BUTTON / 2 * unit);
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x40ffffff), shape, null));
    }

    @Override
    protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        if (mist == null || width == 0 || height == 0) return;
        float scale = Math.max((float) width / mist.getWidth(), (float) height / mist.getHeight());
        Matrix place = new Matrix();
        place.setScale(scale, scale);
        // What does not fit goes off the sides and the top: the bright clouds are at the bottom.
        place.postTranslate((width - scale * mist.getWidth()) / 2, height - scale * mist.getHeight());
        BitmapShader picture = new BitmapShader(mist, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        picture.setLocalMatrix(place);
        paint.setShader(picture);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        canvas.drawRoundRect(0, 0, getWidth(), getHeight(), CORNER * unit, CORNER * unit, paint);
    }

    /**
     * One UI's list is white (or grey, at night) from top to bottom, and paints the gaps between its cards over. This card
     * has its own corners. So the colour of the gap below goes under the card, and under the thin strip after each row.
     */
    RecyclerView.ItemDecoration ground() {
        return new RecyclerView.ItemDecoration() {
            private final Paint gap = new Paint();
            @Override public void onDraw(Canvas canvas, RecyclerView list, RecyclerView.State state) {
                View row = (View) getParent();
                View next = row == null ? null : list.getChildAt(list.indexOfChild(row) + 1);
                if (next == null || row.getParent() != list || !(next.getBackground() instanceof ColorDrawable)) return;
                gap.setColor(((ColorDrawable) next.getBackground()).getColor());
                canvas.drawRect(0, row.getTop(), list.getWidth(), next.getTop(), gap);
            }
        };
    }

    private static void put(TextView view, String words) {
        view.setVisibility(words == null ? INVISIBLE : VISIBLE);
        if (words != null && !words.contentEquals(view.getText())) view.setText(words);
    }

    private TextView line(Context ctx, float size, int weight, int color) {
        TextView view = new TextView(ctx);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        view.setTypeface(Typeface.create(Typeface.create("sec", Typeface.NORMAL), weight, false));
        view.setTextColor(color);
        view.setGravity(Gravity.CENTER_HORIZONTAL);
        return view;
    }

    private LinearLayout.LayoutParams row(float above) {
        LinearLayout.LayoutParams place = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        place.topMargin = px(above);
        return place;
    }

    private int px(float dp) {
        return Math.round(dp * unit);
    }
}
