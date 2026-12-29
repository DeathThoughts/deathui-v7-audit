import android.app.ActivityThread;
import android.app.Application;
import android.app.Instrumentation;
import android.app.Notification;
import android.app.job.JobInfo;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.res.CompatibilityInfo;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Typeface;
import android.os.Binder;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.IInterface;
import android.os.Looper;
import android.os.ServiceManager;
import android.os.SystemClock;
import android.view.DisplayInfo;
import android.view.View;
import android.view.View.MeasureSpec;
import android.view.ViewGroup;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.lang.reflect.Array;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * Opens a page of the Settings app on the virtual phone, uses it like a person and draws it into pictures. The framework,
 * the app, its resources and the fonts are the ROM's own. There is no system server on the virtual phone and no window,
 * so every service that does not answer is replaced by one that says nothing, and the page draws straight into a bitmap.
 *
 * The arguments are NAME=VALUE: page, dex (files with SettingsPage and maybe a newer page), commands (a file), out (a
 * folder), data (the app's folder), and night, lang, font, width, height, dpi, assets for how it looks. The commands, one
 * a line:
 *
 *   draw NAME               a picture of the page as it is now
 *   tap TEXT                press what has this text on it
 *   until REGEX SECONDS     wait until the page says something that fits
 *   wait SECONDS
 *   show NAME=VALUE ...     put the updates into a made-up state, see SettingsPage.show
 *   background WHAT         what the updates do without their page, see SettingsPage.background
 *   leave                   go away from the page, and count the animations that still run then
 *   tree                    print all views with their places
 *
 * Notifications and jobs are printed when the app asks for them.
 */
public class Page {
    private static final String APP = "com.android.settings", APK = "/system/priv-app/SecSettings/SecSettings.apk";
    private static final int STEP_MS = 150;
    private static final String[] MORE_SERVICES = {"package", "activity", "activity_task", "window", "display", "user", "content",
        "input", "permissionmgr", "platform_compat", "SurfaceFlingerAIDL", "autofill", "accessibility", "deviceidle", "power",
        "thermalservice", "batterystats", "game", "webviewupdate"};
    /** What the services say that must not say nothing. */
    private static final Map<String, Object> ANSWERS = new HashMap<>();

    private static Map<String, String> options;
    private static int width, height;
    private static View view;
    private static Class<?> settings;

    public static void main(String[] arguments) {
        try {
            open(arguments);
            for (String line : Files.readAllLines(Paths.get(options.get("commands")))) if (!line.trim().isEmpty()) run(line.trim());
            say("done");
            System.exit(0);
        } catch (Throwable e) {
            while (e.getCause() != null) e = e.getCause();
            say("FAILED " + e);
            for (int i = 0; i < Math.min(20, e.getStackTrace().length); i++) say("   at " + e.getStackTrace()[i]);
            System.exit(1);
        }
    }

    private static void say(String text) {
        System.out.println("page: " + text);
    }

    // The commands

    private static void run(String line) throws Exception {
        String[] words = line.split(" ", 2);
        switch (words[0]) {
            case "draw": draw(words[1]); break;
            case "tap": say("tap " + words[1] + ": " + (tap(view, words[1]) ? "done" : "NOT FOUND")); break;
            case "until": until(words[1].substring(0, words[1].lastIndexOf(' ')), words[1].substring(words[1].lastIndexOf(' ') + 1)); break;
            case "wait": until(null, words[1]); break;
            case "show": settings.getMethod("show", Map.class).invoke(null, values(words[1].split(" "))); break;
            case "background": settings.getMethod("background", String.class).invoke(null, words[1]); break;
            case "leave":
                Method running = Class.forName("android.animation.AnimationHandler").getMethod("getAnimationCount");
                Object before = running.invoke(null);
                settings.getMethod("leave").invoke(null);
                loop(1000);
                say("away: " + before + " animations before, " + running.invoke(null) + " now");
                break;
            case "tree": place(STEP_MS); tree(view, 0, 0, ""); break;
            default: throw new IllegalArgumentException(line);
        }
    }

    private static String shown = "";

    private static void until(String wanted, String seconds) throws Exception {
        long end = SystemClock.uptimeMillis() + 1000 * Long.parseLong(seconds);
        do {
            place(STEP_MS);
            String now = (String) settings.getMethod("state").invoke(null);
            // A line for every tenth of the way is enough.
            if (!now.replaceAll("\\d%", "%").equals(shown.replaceAll("\\d%", "%"))) say(now);
            shown = now;
            if (wanted != null && Pattern.compile(wanted).matcher(now).find()) return;
        } while (SystemClock.uptimeMillis() < end);
        if (wanted != null) throw new IllegalStateException("waited for " + wanted + ", and it is " + shown);
    }

    private static void draw(String name) throws Exception {
        for (int i = 0; i < 6; i++) place(STEP_MS); // until nothing moves any more
        Bitmap picture = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        view.draw(new Canvas(picture));
        try (OutputStream out = new FileOutputStream(options.get("out") + "/" + name + ".png")) {
            picture.compress(Bitmap.CompressFormat.PNG, 100, out);
        }
        say("drawn " + name);
    }

    private static boolean tap(View at, String text) {
        if (at.getVisibility() != View.VISIBLE) return false;
        if (at instanceof TextView && text.contentEquals(((TextView) at).getText())) {
            while (at != null && !at.isClickable()) at = at.getParent() instanceof View ? (View) at.getParent() : null;
            return at != null && at.performClick();
        }
        if (at instanceof ViewGroup) {
            for (int i = 0; i < ((ViewGroup) at).getChildCount(); i++) if (tap(((ViewGroup) at).getChildAt(i), text)) return true;
        }
        return false;
    }

    private static void tree(View at, int x, int y, String in) {
        x += at.getLeft();
        y += at.getTop();
        say(in + at.getClass().getSimpleName() + " " + x + "," + y + " " + at.getWidth() + "x" + at.getHeight()
            + (at.getVisibility() == View.VISIBLE ? "" : " hidden") + (at instanceof TextView ? " '" + ((TextView) at).getText() + "'" : ""));
        if (!(at instanceof ViewGroup)) return;
        for (int i = 0; i < ((ViewGroup) at).getChildCount(); i++) {
            tree(((ViewGroup) at).getChildAt(i), x - at.getScrollX(), y - at.getScrollY(), in + " ");
        }
    }

    private static void place(long milliseconds) {
        view.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY));
        view.layout(0, 0, width, height);
        loop(milliseconds);
    }

    /** Let the main thread work for this time. */
    private static void loop(long milliseconds) {
        final RuntimeException stop = new RuntimeException();
        new Handler(Looper.myLooper()).postAtTime(new Runnable() {
            @Override public void run() { throw stop; }
        }, SystemClock.uptimeMillis() + milliseconds);
        while (true) {
            try {
                Looper.loop();
            } catch (RuntimeException e) {
                if (e == stop) return;
                say("in the main thread: " + e);
                e.printStackTrace(System.out);
            }
        }
    }

    // The app without a system server

    private static Map<String, String> values(String[] words) {
        Map<String, String> values = new HashMap<>();
        for (String word : words) values.put(word.substring(0, word.indexOf('=')), word.substring(word.indexOf('=') + 1));
        return values;
    }

    private static int number(String name, int otherwise) {
        return Integer.parseInt(options.getOrDefault(name, String.valueOf(otherwise)));
    }

    private static void open(String[] arguments) throws Exception {
        options = values(arguments);
        width = number("width", 1080);
        height = number("height", 2340);
        int dpi = number("dpi", 450);
        Looper.prepareMainLooper();
        replaceServices(display(dpi));
        method(Typeface.class, "loadPreinstalledSystemFontMap", 0).invoke(null);
        Class<?> memory = Class.forName("com.android.internal.os.ApplicationSharedMemory");
        method(memory, "setInstance", 1).invoke(null, method(memory, "create", 0).invoke(null));
        ActivityThread thread = ActivityThread.systemMain();
        ApplicationInfo info = app();
        Object loaded = null;
        for (Method m : ActivityThread.class.getDeclaredMethods()) {
            if (!m.getName().equals("getPackageInfoNoCheck") || m.getParameterCount() > 2) continue;
            m.setAccessible(true);
            loaded = m.getParameterCount() == 1 ? m.invoke(thread, info) : m.invoke(thread, info, CompatibilityInfo.DEFAULT_COMPATIBILITY_INFO);
        }
        // What comes first in the path wins, so a newer page can lie over the one of the ROM.
        ClassLoader code = (ClassLoader) Class.forName("dalvik.system.PathClassLoader").getConstructor(String.class, ClassLoader.class)
            .newInstance(options.get("dex") + ":" + APK, ClassLoader.getSystemClassLoader().getParent());
        field(loaded.getClass(), "mClassLoader").set(loaded, code);
        field(loaded.getClass(), "mDefaultClassLoader").set(loaded, code);
        Thread.currentThread().setContextClassLoader(code);
        Context plain = (Context) method(Class.forName("android.app.ContextImpl"), "createAppContext", 2).invoke(null, thread, loaded);
        Context context = plain.createConfigurationContext(look(dpi));
        Application application = Instrumentation.newApplication(code.loadClass(APP + ".SettingsApplication"), context);
        field(loaded.getClass(), "mApplication").set(loaded, application);
        field(ActivityThread.class, "mInitialApplication").set(thread, application);
        settings = code.loadClass("SettingsPage");
        view = (View) settings.getMethod("open", Context.class, ActivityThread.class, Map.class).invoke(null, context, thread, options);
        place(STEP_MS);
    }

    private static DisplayInfo display(int dpi) {
        DisplayInfo info = new DisplayInfo();
        info.logicalWidth = info.appWidth = info.largestNominalAppWidth = info.smallestNominalAppWidth = width;
        info.logicalHeight = info.appHeight = info.largestNominalAppHeight = info.smallestNominalAppHeight = height;
        info.logicalDensityDpi = dpi;
        info.physicalXDpi = info.physicalYDpi = dpi;
        info.type = 1;
        info.name = "drawn";
        info.uniqueId = "local:0";
        return info;
    }

    private static Configuration look(int dpi) {
        Configuration look = new Configuration();
        look.setToDefaults();
        look.densityDpi = dpi;
        look.screenWidthDp = look.smallestScreenWidthDp = width * 160 / dpi;
        look.screenHeightDp = height * 160 / dpi;
        look.orientation = Configuration.ORIENTATION_PORTRAIT;
        look.fontScale = Float.parseFloat(options.getOrDefault("font", "1"));
        look.setLocale(Locale.forLanguageTag(options.getOrDefault("lang", "en-US")));
        look.uiMode = Configuration.UI_MODE_TYPE_NORMAL | (number("night", 0) == 1 ? Configuration.UI_MODE_NIGHT_YES : Configuration.UI_MODE_NIGHT_NO);
        look.screenLayout = Configuration.SCREENLAYOUT_SIZE_NORMAL | Configuration.SCREENLAYOUT_LONG_YES | Configuration.SCREENLAYOUT_LAYOUTDIR_LTR;
        return look;
    }

    private static ApplicationInfo app() throws Exception {
        ApplicationInfo info = new ApplicationInfo();
        info.packageName = info.processName = APP;
        info.uid = 1000;
        info.targetSdkVersion = Build.VERSION.SDK_INT;
        info.minSdkVersion = 34;
        info.sourceDir = info.publicSourceDir = APK;
        info.dataDir = info.deviceProtectedDataDir = info.credentialProtectedDataDir = options.get("data");
        new File(info.dataDir).mkdirs();
        info.flags = ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_HAS_CODE | ApplicationInfo.FLAG_SUPPORTS_RTL;
        field(ApplicationInfo.class, "primaryCpuAbi").set(info, "arm64-v8a");
        PackageInfo known = new PackageInfo();
        known.packageName = APP;
        known.applicationInfo = info;
        known.versionName = Build.VERSION.RELEASE;
        ANSWERS.put("IPackageManager.getApplicationInfo", info);
        ANSWERS.put("IPackageManager.getPackageInfo", known);
        return info;
    }

    @SuppressWarnings("unchecked")
    private static void replaceServices(DisplayInfo display) throws Exception {
        List<String> names = new ArrayList<>(List.of(MORE_SERVICES));
        for (Field f : Context.class.getDeclaredFields()) {
            if (!f.getName().endsWith("_SERVICE") || f.getType() != String.class) continue;
            f.setAccessible(true);
            names.add((String) f.get(null));
        }
        Map<String, IBinder> cache = (Map<String, IBinder>) field(ServiceManager.class, "sCache").get(null);
        for (String name : names) if (!cache.containsKey(name) && ServiceManager.checkService(name) == null) cache.put(name, new Quiet());
        ANSWERS.put("IDisplayManager.getDisplayInfo", display);
        ANSWERS.put("IDisplayManager.getDisplayIds", new int[] {0});
        for (String yes : new String[] {"IUserManager.isUserUnlocked", "IUserManager.isUserUnlockingOrUnlocked", "IUserManager.isUserRunning",
                "IPackageManager.isPackageAvailable", "IPowerManager.isInteractive"}) ANSWERS.put(yes, true);
    }

    /** A service that answers every call with nothing. */
    private static class Quiet extends Binder {
        private final Map<String, IInterface> faces = new HashMap<>();

        @Override public IInterface queryLocalInterface(String name) {
            try {
                if (!faces.containsKey(name)) faces.put(name, (IInterface) quiet(Class.forName(name), this));
                return faces.get(name);
            } catch (ClassNotFoundException e) {
                return null;
            }
        }
    }

    private static Object quiet(final Class<?> face, final IBinder binder) {
        return Proxy.newProxyInstance(face.getClassLoader(), new Class<?>[] {face}, new InvocationHandler() {
            @Override public Object invoke(Object self, Method m, Object[] arguments) throws Exception {
                if (m.getName().equals("asBinder")) return binder;
                if (m.getName().equals("hashCode") && m.getParameterCount() == 0) return System.identityHashCode(self);
                if (m.getName().equals("equals") && m.getParameterCount() == 1) return self == arguments[0];
                if (m.getName().equals("toString") && m.getParameterCount() == 0) return "quiet " + face.getSimpleName();
                String question = face.getSimpleName() + "." + m.getName();
                hear(question, arguments);
                return ANSWERS.containsKey(question) ? ANSWERS.get(question) : nothing(m.getReturnType());
            }
        });
    }

    /** What a person would see of it, or what is left for later. */
    private static void hear(String question, Object[] arguments) {
        if (question.equals("INotificationManager.cancelNotificationWithTag")) say("notification gone");
        for (Object argument : arguments == null ? new Object[0] : arguments) {
            if (argument instanceof Notification && question.startsWith("INotificationManager.enqueue")) {
                Notification news = (Notification) argument;
                say("notification: " + news.extras.getCharSequence(Notification.EXTRA_TITLE) + " | " + String.valueOf(news.extras.getCharSequence(Notification.EXTRA_TEXT)).replace('\n', '/')
                    + " | " + news.getChannelId() + (news.extras.getInt(Notification.EXTRA_PROGRESS_MAX) == 0 ? "" : " " + news.extras.getInt(Notification.EXTRA_PROGRESS) + "%"));
            } else if (argument instanceof JobInfo && question.equals("IJobScheduler.schedule")) {
                JobInfo job = (JobInfo) argument;
                say("job: " + Integer.toHexString(job.getId()) + " in " + job.getService().getShortClassName() + (job.isPeriodic() ? ", every " + job.getIntervalMillis() / 3600_000 + " hours" : ", at once"));
            }
        }
    }

    private static Object nothing(Class<?> type) throws Exception {
        if (type == void.class) return null;
        if (type.isPrimitive()) return Array.get(Array.newInstance(type, 1), 0);
        if (type.getName().endsWith("ParceledListSlice")) return type.getMethod("emptyList").invoke(null);
        if (type == List.class) return new ArrayList<>();
        if (type == Map.class) return new HashMap<>();
        if (type.isArray()) return Array.newInstance(type.getComponentType(), 0);
        return type.isInterface() && IInterface.class.isAssignableFrom(type) ? quiet(type, new Quiet()) : null;
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        for (; type != null; type = type.getSuperclass()) {
            for (Field f : type.getDeclaredFields()) {
                if (!f.getName().equals(name)) continue;
                f.setAccessible(true);
                return f;
            }
        }
        throw new NoSuchFieldException(name);
    }

    private static Method method(Class<?> type, String name, int parameters) throws NoSuchMethodException {
        for (Method m : type.getDeclaredMethods()) {
            if (!m.getName().equals(name) || m.getParameterCount() != parameters) continue;
            m.setAccessible(true);
            return m;
        }
        throw new NoSuchMethodException(type + "." + name);
    }
}
