import android.app.Activity;
import android.app.ActivityThread;
import android.app.Application;
import android.app.Instrumentation;
import android.app.job.JobParameters;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.res.AssetManager;
import android.content.res.Configuration;
import android.os.Binder;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.UpdateEngine;
import android.view.Display;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.FrameLayout;
import androidx.appcompat.app.AppCompatActivity;
import androidx.fragment.app.BackStackRecord;
import androidx.fragment.app.Fragment;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Map;

/** The part of Page that is made of the Settings app's own classes: an activity with one of its pages. */
public class SettingsPage {
    public static class Host extends AppCompatActivity {}

    private static final int FRAME = 0x00c0ffee;
    private static final String OURS = "com.deathui.afterlife.settings.";
    private static Host host;
    private static Fragment page;

    public static View open(Context context, ActivityThread thread, Map<String, String> options) throws Exception {
        ActivityInfo info = new ActivityInfo();
        info.packageName = "com.android.settings";
        info.name = "com.android.settings.SubSettings";
        info.applicationInfo = context.getApplicationInfo();
        info.theme = context.getResources().getIdentifier("Theme.SubSettings", "style", info.packageName);
        host = new Host();
        attach(context, thread, info);
        host.setTheme(info.theme);
        if (options.containsKey("assets")) AssetManager.class.getMethod("addAssetPath", String.class).invoke(host.getAssets(), options.get("assets"));
        step("performCreate", 1);
        FrameLayout frame = new FrameLayout(host);
        frame.setId(FRAME);
        host.setContentView(frame);
        fillHome(context);
        page = (Fragment) ours(options.get("page")).getDeclaredConstructor().newInstance();
        if (options.containsKey("cat")) {
            Bundle category = new Bundle();
            category.putString("cat", options.get("cat"));
            Fragment.class.getMethod("setArguments", Bundle.class).invoke(page, category);
        }
        step("performStart", -1);
        step("performResume", -1);
        BackStackRecord change = new BackStackRecord(host.getSupportFragmentManager());
        change.replace(FRAME, page, "page");
        change.commitNow();
        View view = host.getWindow().getDecorView();
        pretendWindow(view);
        return view;
    }

    /** The main screen wants the rows that other apps add to it. Without a package manager there are none. */
    @SuppressWarnings("unchecked")
    private static void fillHome(Context context) throws Exception {
        String home = "com.android.settings.category.ia.homepage";
        Class<?> manager = ours("com.android.settings.dashboard.CategoryManager");
        Object categories = manager.getMethod("get", Context.class).invoke(null, context);
        manager.getMethod("getTilesByCategory", Context.class, String.class).invoke(categories, context, home);
        ((Map<String, Object>) field(manager, "mCategoryByKeyMap").get(categories)).putIfAbsent(home,
            ours("com.android.settingslib.drawer.DashboardCategory").getConstructor(String.class).newInstance(home));
    }

    /** What is going on with an update, in one line: the state, its details, and the two texts of the card. */
    public static String state() throws Exception {
        Object updates = updates();
        StringBuilder line = new StringBuilder();
        for (String name : new String[] {"state", "step", "trouble", "code"}) line.append(field(updates.getClass(), name).get(updates)).append(' ');
        for (String name : new String[] {"title", "text"}) {
            Method words = ours(OURS + "UpdateText").getDeclaredMethod(name, Context.class, updates.getClass());
            words.setAccessible(true);
            line.append("| ").append(((String) words.invoke(null, host, updates)).replace('\n', '/')).append(' ');
        }
        return line.toString();
    }

    /**
     * Pictures of states that are hard to reach. state, trouble and step are the names in Updates, part goes from 0 to 1,
     * list is a file with the list of a channel, doing is a build, since is a time in milliseconds.
     */
    @SuppressWarnings({"unchecked", "rawtypes"})
    public static void show(Map<String, String> wanted) throws Exception {
        Object updates = updates();
        Field engine = field(updates.getClass(), "engine");
        if (engine.get(updates) != null) { // the real one would say what is really going on
            ((UpdateEngine) engine.get(updates)).unbind();
            engine.set(updates, null);
            Thread.sleep(300);
        }
        ((Handler) field(updates.getClass(), "main").get(updates)).removeCallbacksAndMessages(null);
        ((SharedPreferences) field(updates.getClass(), "memory").get(updates)).edit().clear()
            .putLong("looked", System.currentTimeMillis()).putLong("since", Long.parseLong(wanted.getOrDefault("since", "0")))
            .putInt("doing", Integer.parseInt(wanted.getOrDefault("doing", "0"))).putString("channel", wanted.getOrDefault("channel", "stable")).commit();
        for (String name : new String[] {"state", "trouble", "step"}) {
            Field f = field(updates.getClass(), name);
            if (wanted.containsKey(name)) f.set(updates, Enum.valueOf((Class<Enum>) f.getType(), wanted.get(name)));
        }
        field(updates.getClass(), "part").set(updates, Float.parseFloat(wanted.getOrDefault("part", "0")));
        if (wanted.containsKey("list")) {
            String text = new String(Files.readAllBytes(Paths.get(wanted.get("list"))), StandardCharsets.UTF_8);
            field(updates.getClass(), "list").set(updates, ours(OURS + "UpdateList").getMethod("read", String.class).invoke(null, text));
        }
        page.getClass().getMethod("onChange").invoke(page);
    }

    /** What Android does when the person goes to the home screen. */
    public static void leave() throws Exception {
        step("performPause", 0);
        step("performStop", -1);
        Method hide = ViewGroup.class.getDeclaredMethod("dispatchVisibilityAggregated", boolean.class);
        hide.setAccessible(true);
        hide.invoke(host.getWindow().getDecorView(), false);
    }

    /** "started" is what happens after a start of the phone. "daily" and "follow" are the two jobs. */
    public static void background(String what) throws Exception {
        Class<?> job = ours(OURS + "UpdateJob");
        if (what.equals("started")) {
            job.getMethod("plan", Context.class).invoke(null, host);
            return;
        }
        Field service = field(job, "SERVICE"), number = field(job, what.toUpperCase());
        JobService runs = (JobService) ours((String) service.get(null)).getDeclaredConstructor().newInstance();
        Method attach = ContextWrapper.class.getDeclaredMethod("attachBaseContext", Context.class);
        attach.setAccessible(true);
        attach.invoke(runs, host.getApplicationContext());
        runs.onBind(null);
        Constructor<?> make = JobParameters.class.getDeclaredConstructors()[0];
        for (Constructor<?> other : JobParameters.class.getDeclaredConstructors()) if (other.getParameterCount() > make.getParameterCount()) make = other;
        make.setAccessible(true);
        Object[] values = new Object[make.getParameterCount()];
        for (int i = 0; i < values.length; i++) values[i] = nothing(make.getParameterTypes()[i]);
        JobParameters parameters = (JobParameters) make.newInstance(values);
        field(JobParameters.class, "jobId").set(parameters, number.get(null));
        runs.onStartJob(parameters);
    }

    private static Object updates() throws Exception {
        Method get = ours(OURS + "Updates").getDeclaredMethod("get", Context.class);
        get.setAccessible(true);
        return get.invoke(null, host);
    }

    private static Class<?> ours(String name) throws ClassNotFoundException {
        return Class.forName(name, true, SettingsPage.class.getClassLoader());
    }

    private static Field field(Class<?> type, String name) throws NoSuchFieldException {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    // An activity without a system server and without a window

    private static void attach(Context context, ActivityThread thread, ActivityInfo info) throws Exception {
        Method attach = method("attach", -1);
        Object[] values = new Object[attach.getParameterCount()];
        for (int i = 0; i < values.length; i++) {
            Class<?> type = attach.getParameterTypes()[i];
            if (type == Context.class) values[i] = context;
            else if (type == ActivityThread.class) values[i] = thread;
            else if (type == Instrumentation.class) values[i] = new Instrumentation();
            else if (type == Application.class) values[i] = thread.getApplication();
            else if (type == Intent.class) values[i] = new Intent().setComponent(new ComponentName(info.packageName, info.name));
            else if (type == ActivityInfo.class) values[i] = info;
            else if (type == CharSequence.class) values[i] = "Settings";
            else if (type == Configuration.class) values[i] = context.getResources().getConfiguration();
            else values[i] = type == IBinder.class ? new Binder() : nothing(type);
        }
        attach.invoke(host, values);
    }

    private static void step(String name, int parameters) throws Exception {
        Method step = method(name, parameters);
        Object[] values = new Object[step.getParameterCount()];
        for (int i = 0; i < values.length; i++) values[i] = step.getParameterTypes()[i] == String.class ? "test" : nothing(step.getParameterTypes()[i]);
        step.invoke(host, values);
    }

    private static Method method(String name, int parameters) throws NoSuchMethodException {
        for (Method m : Activity.class.getDeclaredMethods()) {
            if (!m.getName().equals(name) || parameters >= 0 && m.getParameterCount() != parameters) continue;
            m.setAccessible(true);
            return m;
        }
        throw new NoSuchMethodException(name);
    }

    /** What a window would do. Without it the views keep their work for later. */
    private static void pretendWindow(View view) throws Exception {
        Class<?> info = Class.forName("android.view.View$AttachInfo"), root = Class.forName("android.view.ViewRootImpl");
        Constructor<?> make = info.getDeclaredConstructors()[0];
        make.setAccessible(true);
        final Display display = host.getDisplay();
        Object[] values = new Object[make.getParameterCount()];
        for (int i = 0; i < values.length; i++) {
            Class<?> type = make.getParameterTypes()[i];
            if (type == Context.class) values[i] = host;
            else if (type == Handler.class) values[i] = new Handler();
            else if (type == Display.class) values[i] = display;
            else if (type == root) values[i] = root.getConstructor(Context.class, Display.class).newInstance(host, display);
            else if (type.isInterface() && type.getName().startsWith("android.view.IW")) values[i] = quiet(type);
        }
        Object attached = make.newInstance(values);
        field(info, "mHasWindowFocus").set(attached, true);
        field(info, "mWindowVisibility").set(attached, View.VISIBLE);
        field(info, "mHardwareAccelerated").set(attached, false);
        field(info, "mInTouchMode").set(attached, true);
        field(View.class, "mParent").set(view, quiet(ViewParent.class)); // a view without a parent is not on the screen
        for (Class<?> type = view.getClass(); ; type = type.getSuperclass()) {
            try {
                Method attach = type.getDeclaredMethod("dispatchAttachedToWindow", info, int.class);
                attach.setAccessible(true);
                attach.invoke(view, attached, 0);
                return;
            } catch (NoSuchMethodException e) {
                // its parent has it
            }
        }
    }

    private static Object quiet(Class<?> face) {
        return Proxy.newProxyInstance(SettingsPage.class.getClassLoader(), new Class<?>[] {face}, new InvocationHandler() {
            @Override public Object invoke(Object self, Method m, Object[] arguments) {
                switch (m.getName()) {
                    case "asBinder": return new Binder();
                    case "hashCode": return 1;
                    case "equals": return self == arguments[0];
                    default: return nothing(m.getReturnType());
                }
            }
        });
    }

    private static Object nothing(Class<?> type) {
        return !type.isPrimitive() || type == void.class ? null : java.lang.reflect.Array.get(java.lang.reflect.Array.newInstance(type, 1), 0);
    }
}
