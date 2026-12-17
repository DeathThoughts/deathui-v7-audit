package dev.codex.glasscenter;

import android.content.ContentResolver;
import android.database.ContentObserver;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import java.util.concurrent.*;

/** One serial worker per host for preferences, stopped automatically when idle. */
public final class Updates {
    private static final ThreadPoolExecutor WORK = new ThreadPoolExecutor(
        0, 1, 10L, TimeUnit.SECONDS, new LinkedBlockingQueue<Runnable>(), new ThreadFactory() {
            public Thread newThread(Runnable r) { return new Thread(r, "GlassPreferences"); }
        });
    public static ExecutorService worker() { return WORK; }
    public static void watch(ContentResolver resolver, Uri uri, final Runnable onRead) {
        final Handler main = new Handler(Looper.getMainLooper());
        final Runnable reload = new Runnable() {
            public void run() { WORK.execute(onRead); }
        };
        ContentObserver observer = new ContentObserver(main) {
            @Override public void onChange(boolean self) {
                main.removeCallbacks(reload);
                main.postDelayed(reload, 60);
            }
        };
        resolver.registerContentObserver(uri, false, observer);
        WORK.execute(onRead);
    }
    private Updates() {}
}
