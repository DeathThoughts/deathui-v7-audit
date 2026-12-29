package com.deathui.afterlife.settings;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.SweepGradient;
import android.view.View;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.LinearInterpolator;

/**
 * The ghost of the Afterlife icon, inside a big halo. The halo is the progress of an update. The eyes say the rest: they
 * look around while the phone looks for updates, smile when all is well, and are crossed out when something failed.
 */
final class Ghost extends View {
    enum Mood { CALM, LOOKING, WORKING, HAPPY, DEAD }

    private static final float SIZE = 148, RING = 63, WIDE = 5;
    /** The icon was drawn on a square of 104, with the ghost in the middle of this height. */
    private static final float ICON = 104, MIDDLE = 52, ZOOM = 1.12f;
    private static final int TRACK = 0x24ffffff, HEAD = 0xfff3e8ff, BODY = 0xfffbf8ff;
    private static final int[] HALO = {0xff7c3aed, 0xffa06bff, 0xffe2ccff, 0xff7c3aed};
    private static final float[] HALO_AT = {0f, 0.55f, 0.97f, 1f};

    private final float unit;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF ring = new RectF();
    private Mood mood = Mood.CALM;
    private float shown, goal, turn;
    private boolean seen;
    private SweepGradient light;
    private ValueAnimator clock, fill;

    Ghost(Context ctx) {
        super(ctx);
        unit = ctx.getResources().getDisplayMetrics().density;
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO); // the text beside it says the same
    }

    /** part: how much of the halo is there, from 0 to 1. */
    void show(Mood newMood, float part) {
        if (newMood != mood) {
            mood = newMood;
            run();
        }
        if (part == goal) return;
        goal = part;
        if (fill != null) fill.cancel();
        if (!isAttachedToWindow()) {
            shown = part;
            invalidate();
            return;
        }
        fill = ValueAnimator.ofFloat(shown, part);
        fill.setDuration(500).setInterpolator(new DecelerateInterpolator());
        fill.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override public void onAnimationUpdate(ValueAnimator now) {
                shown = (Float) now.getAnimatedValue();
                invalidate();
            }
        });
        fill.start();
    }

    /** It only moves while something goes on and somebody sees it. */
    private void run() {
        boolean moves = seen && (mood == Mood.LOOKING || mood == Mood.WORKING);
        if (moves == (clock != null)) return;
        if (!moves) {
            clock.cancel();
            clock = null;
            turn = 0;
            invalidate();
            return;
        }
        clock = ValueAnimator.ofFloat(0, 1);
        clock.setDuration(2600).setInterpolator(new LinearInterpolator());
        clock.setRepeatCount(ValueAnimator.INFINITE);
        clock.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override public void onAnimationUpdate(ValueAnimator now) {
                turn = (Float) now.getAnimatedValue();
                invalidate();
            }
        });
        clock.start();
    }

    /** Android also says so when the app goes to the background and when the view leaves its window. */
    @Override
    public void onVisibilityAggregated(boolean visible) {
        super.onVisibilityAggregated(visible);
        seen = visible;
        run();
    }

    @Override
    protected void onDetachedFromWindow() {
        if (fill != null) fill.cancel();
        shown = goal;
        seen = false;
        run();
        super.onDetachedFromWindow();
    }

    @Override
    protected void onMeasure(int width, int height) {
        int side = Math.round(SIZE * unit);
        setMeasuredDimension(side, side);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float middle = getWidth() / 2f, radius = RING * unit;
        ring.set(middle - radius, middle - radius, middle + radius, middle + radius);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeWidth(WIDE * unit);
        paint.setColor(TRACK);
        canvas.drawOval(ring, paint);

        boolean looks = mood == Mood.LOOKING;
        float length = looks ? 80 : 360 * shown, start = looks ? 360 * turn - 90 : -90;
        if (length > 0 && mood != Mood.DEAD) {
            if (light == null) light = new SweepGradient(middle, middle, HALO, HALO_AT);
            Matrix turned = new Matrix();
            // A short arc shows the end of the light, a long one all of it.
            turned.setRotate(start + length - 360 * 0.97f, middle, middle);
            light.setLocalMatrix(turned);
            paint.setShader(light);
            for (int[] glow : new int[][] {{15, 34}, {10, 60}, {(int) WIDE, 255}}) {
                paint.setStrokeWidth(glow[0] * unit);
                paint.setAlpha(glow[1]);
                canvas.drawArc(ring, start, length, false, paint);
            }
            paint.setShader(null);
            paint.setAlpha(255);
            if (length < 360) {
                double angle = Math.toRadians(start + length);
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(HEAD);
                canvas.drawCircle(middle + radius * (float) Math.cos(angle), middle + radius * (float) Math.sin(angle), 4 * unit, paint);
            }
        }

        float floats = (float) Math.sin(2 * Math.PI * turn), scale = unit * ZOOM;
        canvas.save();
        canvas.translate(middle - ICON / 2 * scale, middle - MIDDLE * scale + (clock == null ? 0 : 2.4f * unit * floats));
        canvas.scale(scale, scale);
        draw(canvas, paint, mood, looks ? 3.2f * floats : 0);
        canvas.restore();
    }

    /** The ghost itself, on a square of 104. Its eyes are holes. */
    private static void draw(Canvas canvas, Paint paint, Mood mood, float glance) {
        Path body = new Path();
        body.addArc(32, 38, 72, 78, 180, 180);
        body.lineTo(72, 78);
        for (int i = 2; i >= 0; i--) body.arcTo(32 + i * 40 / 3f, 71, 32 + (i + 1) * 40 / 3f, 85, 0, 180, false);
        body.close();
        Path eyes = new Path();
        paint.setColor(BODY);
        paint.setStyle(Paint.Style.FILL);
        if (mood == Mood.CALM || mood == Mood.LOOKING || mood == Mood.WORKING) {
            for (float x : new float[] {44.5f, 59.5f}) eyes.addOval(x - 3.4f + glance, 55, x + 3.4f + glance, 64, Path.Direction.CW);
            body.op(eyes, Path.Op.DIFFERENCE);
            canvas.drawPath(body, paint);
        } else {
            for (float x : new float[] {44.5f, 59.5f}) {
                if (mood == Mood.HAPPY) {
                    eyes.addArc(x - 4, 56.5f, x + 4, 65, 200, 140);
                } else {
                    eyes.moveTo(x - 3.2f, 56.5f);
                    eyes.lineTo(x + 3.2f, 62.9f);
                    eyes.moveTo(x + 3.2f, 56.5f);
                    eyes.lineTo(x - 3.2f, 62.9f);
                }
            }
            Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
            line.setStyle(Paint.Style.STROKE);
            line.setStrokeCap(Paint.Cap.ROUND);
            line.setStrokeWidth(2.7f);
            Path holes = new Path();
            line.getFillPath(eyes, holes);
            body.op(holes, Path.Op.DIFFERENCE);
            canvas.drawPath(body, paint);
        }
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(4.6f);
        canvas.drawOval(35.3f, 21.3f, 68.7f, 30.7f, paint);
    }

    /** The ghost alone in one colour, as the small icon of a notification. */
    static Bitmap icon(int size) {
        Bitmap picture = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(picture);
        float scale = size / 72f;
        canvas.scale(scale, scale);
        canvas.translate(36 - ICON / 2, 36 - MIDDLE);
        draw(canvas, new Paint(Paint.ANTI_ALIAS_FLAG), Mood.CALM, 0);
        return picture;
    }
}
