package dev.codex.oneuiliveblur;

import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;

/** Keep the moving highlights, release the gravity listener whenever the shade closes. */
final class ShadeSensor {
    private static SensorManager manager;
    private static Sensor gravity;
    private static SensorEventListener listener;
    private static boolean registered;

    static synchronized void bind(Context context, SensorEventListener target) {
        try {
            manager = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
            if (manager == null) return;
            gravity = manager.getDefaultSensor(Sensor.TYPE_GRAVITY);
            listener = target;
            visible(GlassEngine.isShadeVisible());
        } catch (RuntimeException ignored) {}
    }
    static synchronized void visible(boolean show) {
        if (show == registered || gravity == null || listener == null) return;
        try {
            if (show) registered = manager.registerListener(listener, gravity, SensorManager.SENSOR_DELAY_UI);
            else {
                manager.unregisterListener(listener);
                registered = false;
            }
        } catch (RuntimeException ignored) {}
    }
}
