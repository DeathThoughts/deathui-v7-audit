package dev.codex.glasscenter;

import de.robv.android.xposed.IXposedHookInitPackageResources;
import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.IXposedHookZygoteInit;
import de.robv.android.xposed.XSharedPreferences;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.callbacks.XC_InitPackageResources.InitPackageResourcesParam;
import de.robv.android.xposed.callbacks.XC_LoadPackage.LoadPackageParam;

/** One entry per LSPosed process. Retain the launcher's resource and zygote callbacks. */
public final class Entry implements IXposedHookLoadPackage, IXposedHookZygoteInit,
        IXposedHookInitPackageResources {
    private static final String SYSTEM = "com.android.systemui";
    private static final String HOME = "com.sec.android.app.launcher";
    private static final String BIO = "com.samsung.android.biometrics.app.setting";
    private static final String LAUNCHER = "com.glass.ios26tilt.Gate";
    private static final String LOCK = "com.monotonnoe.oneglass.engine.Entry";
    private static boolean installed;
    private static XSharedPreferences config;
    public static volatile boolean cardsReady;

    private static Object create(String name) throws Exception {
        return Class.forName(name, true, Entry.class.getClassLoader()).getConstructor().newInstance();
    }

    private static boolean on(String key) {
        try {
            if (config == null) config = new XSharedPreferences("dev.codex.glasscenter", "suite");
            return config.getBoolean(key, true);
        } catch (Throwable error) {
            XposedBridge.log(error);
            return true;
        }
    }

    private static boolean install(String name, LoadPackageParam p) {
        try {
            ((IXposedHookLoadPackage) create(name)).handleLoadPackage(p);
            return true;
        } catch (Throwable error) {
            XposedBridge.log("Glass Center / " + name + " / " + p.processName);
            XposedBridge.log(error);
            return false;
        }
    }

    @Override public void initZygote(StartupParam p) {
        // Gate stores the resource hook in a static field. Do not read user preferences in zygote.
        try { ((IXposedHookZygoteInit) create(LAUNCHER)).initZygote(p); }
        catch (Throwable error) { XposedBridge.log(error); }
    }

    @Override public void handleInitPackageResources(InitPackageResourcesParam p) {
        if (!SYSTEM.equals(p.packageName) || !on("launcher")) return;
        try { ((IXposedHookInitPackageResources) create(LAUNCHER)).handleInitPackageResources(p); }
        catch (Throwable error) { XposedBridge.log(error); }
    }

    @Override public void handleLoadPackage(LoadPackageParam p) {
        boolean ui = SYSTEM.equals(p.packageName);
        boolean bio = BIO.equals(p.packageName);
        if (!ui && !bio && !HOME.equals(p.packageName)) return;
        if (!p.packageName.equals(p.processName)) return;
        synchronized (Entry.class) {
            if (installed) return;
            installed = true;
        }
        if (on("oneglass")) install(LOCK, p);
        if (bio) return;
        if (on("launcher")) install(LAUNCHER, p);
        if (on("fluid")) install("dev.flexy.fluidmotion.Entry", p);
        boolean notifications = on("notifications") && install("dev.codex.iosnotifications.Module", p);
        if (ui && on("glass")) {
            boolean glass = install("dev.codex.oneuiliveblur.LiquidGlassModule", p);
            cardsReady = glass && notifications;
            // NotificationMotion supplies this same SecQpBlurController hook.
            if (!notifications) install("dev.codex.blurspring.BlurSpring", p);
        }
    }
}
