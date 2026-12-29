package com.deathui.afterlife.settings;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.SystemProperties;
import android.os.UpdateEngine;
import android.os.UpdateEngineCallback;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Updates over the air. This class reads the list of the chosen channel, gives a package to Android's own update engine
 * and follows it. The engine downloads and installs into the slot that the phone does not run from, also when this app
 * is gone, and the next start takes that slot. docs/OTA.md has the whole story.
 *
 * There is one of it in the Settings app, and everything happens on the main thread, except for the download of the list.
 */
public final class Updates {
    public static final String STABLE = "stable", EXPERIMENTAL = "experimental";

    enum State { UNKNOWN, LOOKING, NEWEST, OFFER, WORKING, READY, FAILED }
    /** What went wrong. The page has the words for it. */
    enum Trouble { NONE, OFFLINE, NO_ANSWER, CHANGED_SYSTEM, BROKEN_OFF, BAD_PACKAGE, NO_ROOM, BUSY, NO_WAY_BACK, NOT_HERE, CAME_BACK, OTHER }
    enum Step { PREPARING, DOWNLOADING, CHECKING, FINISHING }
    interface Watcher { void onChange(); }

    /** stable.txt and experimental.txt are here. */
    private static final String SERVER = "https://raw.githubusercontent.com/DeathThoughts/DeathUI-Updates/main/";
    /** Another place for them, for a mirror or a test. Only root and the system can set it. */
    private static final String OTHER_SERVER = Toggles.PREFIX + "server";
    private static final int PATIENCE_MS = 15_000, LONGEST_LIST = 1 << 18;

    // android.os.UpdateEngine.UpdateStatusConstants and ErrorCodeConstants
    private static final int IDLE = 0, DOWNLOADING = 3, VERIFYING = 4, FINALIZING = 5, NEEDS_RESTART = 6, CLEANING_UP = 11;
    private static final int SUCCESS = 0, OTHER_SYSTEM = 20, STOPPED = 48, NO_SPACE = 60;

    // The ROM's own step (update.sh): init starts it when QUESTION changes and after an update, and it answers in the others.
    private static final String MARK = "ota.warm_reset.mark", QUESTION = "sys.afterlife.update", ANSWER = "ota.warm_reset.fit";
    private static final String FITS = "ok", ROOT = "root";
    private static final int POLL_MS = 500, MARK_POLLS = 120, ANSWER_POLLS = 40;

    // What has to outlive this app.
    private static final String CHANNEL = "channel", LIST = "list", LIST_OF = "list_of", LOOKED = "looked", DOING = "doing",
            WANTED = "wanted", SINCE = "since", DAILY = "daily", TOLD = "told";

    private static Updates only;

    private final Context ctx;
    private final SharedPreferences memory;
    private final Handler main = new Handler(Looper.getMainLooper());
    private UpdateEngine engine;
    private Watcher watcher;
    private State state = State.UNKNOWN;
    private Trouble trouble = Trouble.NONE;
    private int code;
    private Step step = Step.DOWNLOADING;
    private float part;
    private UpdateList list;
    private boolean cleaning, waiting, arrived, missing;

    static Updates get(Context ctx) {
        if (only == null) only = new Updates(ctx.getApplicationContext());
        return only;
    }

    private Updates(Context app) {
        ctx = app;
        memory = app.createDeviceProtectedStorageContext().getSharedPreferences("afterlife_updates", Context.MODE_PRIVATE);
        // Did the last update need only a restart? If this is not its build, the engine knows whether that is still so.
        int wanted = memory.getInt(WANTED, 0);
        arrived = wanted != 0 && wanted == installed();
        missing = wanted != 0 && !arrived;
        if (arrived) memory.edit().remove(WANTED).remove(DOING).putLong(SINCE, System.currentTimeMillis()).apply();
        String known = memory.getString(LIST, null);
        if (known != null && channel().equals(memory.getString(LIST_OF, null))) {
            try {
                list = UpdateList.read(known);
            } catch (IllegalArgumentException e) {
                Log.w("Afterlife", "the list from the last time is not good", e);
            }
        }
        decide();
        try {
            engine = new UpdateEngine();
            engine.bind(new UpdateEngineCallback() {
                @Override public void onStatusUpdate(int status, float percent) { says(status, percent); }
                @Override public void onPayloadApplicationComplete(int result) { ends(result); }
            }, main);
        } catch (RuntimeException e) {
            Log.w("Afterlife", "no update engine", e);
            engine = null;
        }
    }

    // What the page asks

    State state() { return state; }
    Trouble trouble() { return trouble; }
    int code() { return code; }
    Step step() { return step; }
    float part() { return part; }
    UpdateList list() { return list; }
    UpdateList.Fit fit() { return list == null ? null : list.fit(installed(), model(), firmware()); }
    /** Android still finishes the last update. It takes some seconds after the first start from the new slot. */
    boolean cleaning() { return cleaning; }
    long looked() { return memory.getLong(LOOKED, 0); }
    /** When this build came, or 0 if it was not by such an update. */
    long since() { return memory.getLong(SINCE, 0); }
    /** The build that is being installed, or waits for the restart, or did not start. */
    int doing() { return memory.getInt(DOING, 0); }
    /** This is the first start of the build that an update brought. */
    boolean arrived() { return arrived; }
    boolean daily() { return memory.getBoolean(DAILY, true); }
    void daily(boolean on) { memory.edit().putBoolean(DAILY, on).apply(); }
    void watch(Watcher who) { watcher = who; }
    /** The page is open. */
    boolean watched() { return watcher != null; }

    /** The number of the running build, from its name. 0 for a build without one. */
    static int installed() {
        Matcher name = Pattern.compile("- BUILD (\\d+)\\]").matcher(Build.DISPLAY);
        return name.find() ? Integer.parseInt(name.group(1)) : 0;
    }

    static boolean experimental() { return Build.DISPLAY.contains("[EXPERIMENTAL"); }

    /** The bootloader knows which A55 it is. The system's own name could be the donor's. */
    private static String model() { return SystemProperties.get("ro.boot.em.model", Build.MODEL); }

    /** The version of the bootloader, and so of the firmware below the ROM. */
    private static String firmware() { return SystemProperties.get("ro.boot.bootloader", ""); }

    String channel() { return memory.getString(CHANNEL, experimental() ? EXPERIMENTAL : STABLE); }

    void channel(String name) {
        if (name.equals(channel())) return;
        memory.edit().putString(CHANNEL, name).apply();
        list = null;
        if (state == State.WORKING || state == State.READY) return;
        state = State.UNKNOWN;
        look(null);
    }

    // The list

    /** Get the list, and then run "after", also when that fails. */
    void look(final Runnable after) {
        if (state == State.WORKING || state == State.READY || state == State.LOOKING) {
            if (after != null) after.run();
            return;
        }
        set(State.LOOKING);
        final String channel = channel();
        new Thread(new Runnable() {
            @Override public void run() {
                UpdateList newest = fetch(STABLE);
                if (channel.equals(EXPERIMENTAL)) {
                    // Whoever wants the experimental builds also gets the stable ones that are newer.
                    UpdateList other = fetch(EXPERIMENTAL);
                    if (newest == null || other != null && other.build() > newest.build()) newest = other;
                }
                final UpdateList found = newest;
                final Trouble problem = online() ? Trouble.NO_ANSWER : Trouble.OFFLINE;
                main.post(new Runnable() {
                    @Override public void run() {
                        looked(channel, found, problem);
                        if (after != null) after.run();
                    }
                });
            }
        }, "afterlife-updates").start();
    }

    private void looked(String channel, UpdateList found, Trouble problem) {
        if (state != State.LOOKING) return; // an update began in between
        if (!channel.equals(channel())) {
            state = State.UNKNOWN;
            look(null);
        } else if (found == null) {
            fail(problem, 0);
        } else {
            list = found;
            memory.edit().putString(LIST, found.text()).putString(LIST_OF, channel).putLong(LOOKED, System.currentTimeMillis()).apply();
            decide();
        }
    }

    /** The list of this channel from the server, or null. */
    private static UpdateList fetch(String channel) {
        try {
            return UpdateList.read(download(channel));
        } catch (IOException | RuntimeException e) { // whatever is wrong with it, Settings must not crash
            Log.w("Afterlife", "no list of " + channel + " updates", e);
            return null;
        }
    }

    private static String download(String channel) throws IOException {
        String server = SystemProperties.get(OTHER_SERVER, "");
        URL address = new URL((server.startsWith("https://") ? server : SERVER) + channel + ".txt");
        HttpURLConnection line = (HttpURLConnection) address.openConnection();
        try {
            line.setConnectTimeout(PATIENCE_MS);
            line.setReadTimeout(PATIENCE_MS);
            line.setUseCaches(false);
            if (line.getResponseCode() != HttpURLConnection.HTTP_OK) throw new IOException("the server answers " + line.getResponseCode());
            ByteArrayOutputStream text = new ByteArrayOutputStream();
            try (InputStream in = line.getInputStream()) {
                byte[] some = new byte[8192];
                for (int n; (n = in.read(some)) > 0; ) {
                    text.write(some, 0, n);
                    if (text.size() > LONGEST_LIST) throw new IOException("this is no list");
                }
            }
            return new String(text.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            line.disconnect();
        }
    }

    private void decide() {
        if (list == null) set(State.UNKNOWN);
        // Someone who came from the other channel may go back to an older build, if there is a package for that.
        else if (list.build() > installed() || list.build() < installed() && fit() != null) set(State.OFFER);
        else set(State.NEWEST);
    }

    // Before an update

    boolean online() {
        return ctx.getSystemService(ConnectivityManager.class).getActiveNetwork() != null;
    }

    boolean metered() {
        return ctx.getSystemService(ConnectivityManager.class).isActiveNetworkMetered();
    }

    /** The percentage that the battery needs, or 0 if it has enough. */
    int needsCharge() {
        Intent battery = ctx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (battery == null) return 0;
        int percent = 100 * battery.getIntExtra("level", 100) / Math.max(1, battery.getIntExtra("scale", 100));
        int need = battery.getIntExtra("plugged", 0) != 0 ? 20 : 40;
        return percent < need ? need : 0;
    }

    /**
     * Before the engine begins, update.sh looks at what this app may not read: the start image, the bootloader and the
     * room of /data. "rooted" runs instead of the update when the start image is not one that we know, because the update
     * would take the root in there away. The person decides, and then the page calls install().
     */
    void begin(final Runnable rooted) {
        memory.edit().putInt(DOING, list.build()).apply();
        work(Step.PREPARING, 0);
        final String question = String.valueOf(SystemClock.elapsedRealtime());
        try {
            SystemProperties.set(QUESTION, question);
        } catch (RuntimeException e) {
            Log.w("Afterlife", "nobody to ask", e);
        }
        main.postDelayed(new Runnable() {
            private int left = ANSWER_POLLS;
            @Override public void run() {
                String[] words = SystemProperties.get(ANSWER, "").split(" ");
                boolean answered = words.length == 2 && words[0].equals(question);
                if (!answered && --left > 0) {
                    main.postDelayed(this, POLL_MS);
                } else if (answered && words[1].equals(FITS)) {
                    install();
                } else if (answered && words[1].equals(ROOT)) {
                    decide();
                    rooted.run();
                } else {
                    Log.w("Afterlife", "no small update here: " + SystemProperties.get(ANSWER, "no answer"));
                    fail(Trouble.NOT_HERE, 0);
                }
            }
        }, POLL_MS);
    }

    // The update

    void install() {
        UpdateList.Fit fit = fit();
        if (fit == null || engine == null) {
            fail(Trouble.NOT_HERE, 0);
            return;
        }
        memory.edit().putInt(DOING, list.build()).apply();
        try {
            engine.applyPayload(fit.address, 0, fit.size, fit.headers);
            work(Step.DOWNLOADING, 0);
            UpdateJob.follow(ctx);
        } catch (RuntimeException e) { // the engine says no: another update, or it has not finished the last one
            Log.w("Afterlife", "the update did not begin", e);
            fail(Trouble.BUSY, 0);
        }
    }

    void stop() {
        try {
            if (engine != null) engine.cancel();
        } catch (RuntimeException e) {
            Log.w("Afterlife", "nothing to stop", e);
        }
    }

    /** Before the restart: the phone stays on its slot, as if nothing had been. */
    void takeBack() {
        missing = false;
        memory.edit().remove(WANTED).remove(DOING).apply();
        try {
            if (engine != null) engine.resetStatus();
        } catch (RuntimeException e) {
            Log.w("Afterlife", "the update stays", e);
        }
    }

    void restart() {
        RestartManager.phone(ctx, null);
    }

    /** It does not say in which order this and ends() come. */
    private void says(int status, float percent) {
        cleaning = status == CLEANING_UP;
        switch (status) {
            case DOWNLOADING: work(Step.DOWNLOADING, 0.6f * percent); break;
            case VERIFYING:   work(Step.CHECKING, 0.6f + 0.38f * percent); break;
            case FINALIZING:  work(Step.FINISHING, 0.98f + 0.02f * percent); break;
            case NEEDS_RESTART: waitForMark(); break;
            case IDLE:
                if (missing) { // it was installed, the phone has started again, and the old build runs
                    missing = false;
                    memory.edit().remove(WANTED).apply();
                    fail(Trouble.CAME_BACK, 0);
                } else if (state == State.WORKING && step != Step.PREPARING || state == State.READY) {
                    decide();
                }
                break;
            default: tell();
        }
    }

    private void ends(int result) {
        switch (result) {
            case SUCCESS:      waitForMark(); break;
            case STOPPED:      decide(); break;
            case OTHER_SYSTEM: fail(Trouble.CHANGED_SYSTEM, result); break;
            case NO_SPACE:     fail(Trouble.NO_ROOM, result); break;
            case 9:            fail(Trouble.BROKEN_OFF, result); break;                       // the transfer
            case 6: case 10: case 11: case 12: fail(Trouble.BAD_PACKAGE, result); break;      // its kind, hash, size, signature
            default:           fail(Trouble.OTHER, result);
        }
    }

    /**
     * The engine has copied the bootloader with a mark that keeps its own try counter off. The ROM's step empties it.
     * Without that the phone could not always come back by itself, so then there is no update.
     */
    private void waitForMark() {
        if (waiting || state == State.READY) return;
        waiting = true;
        missing = false;
        work(Step.FINISHING, 1);
        main.post(new Runnable() {
            private int left = MARK_POLLS;
            @Override public void run() {
                String mark = SystemProperties.get(MARK, "");
                if (mark.isEmpty() && --left > 0) {
                    main.postDelayed(this, POLL_MS);
                    return;
                }
                waiting = false;
                if (mark.equals("empty")) {
                    memory.edit().putInt(WANTED, doing()).apply();
                    set(State.READY);
                } else {
                    takeBack();
                    fail(Trouble.NO_WAY_BACK, 0);
                }
            }
        });
    }

    // The news

    /** Whether there is something for the person to do. */
    boolean calls() {
        return state == State.OFFER && list.build() > installed() || state == State.READY || trouble == Trouble.CAME_BACK;
    }

    /** Whether the person still has to hear about this offer. It says so only once for each build. */
    boolean tellsNow() {
        if (state != State.OFFER || list.build() <= installed() || memory.getInt(TOLD, 0) == list.build()) return false;
        memory.edit().putInt(TOLD, list.build()).apply();
        return true;
    }

    private void work(Step now, float done) {
        if (state == State.WORKING && step == now && (int) (part * 100) == (int) (done * 100)) return;
        step = now;
        part = done;
        set(State.WORKING);
    }

    private void fail(Trouble why, int number) {
        trouble = why;
        code = number;
        set(State.FAILED);
    }

    private void set(State now) {
        state = now;
        if (now != State.FAILED) trouble = Trouble.NONE;
        tell();
    }

    private void tell() {
        if (watcher != null) watcher.onChange();
    }
}
