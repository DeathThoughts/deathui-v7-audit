package com.deathui.afterlife.hooks;

import android.app.Instrumentation;
import android.content.Context;
import android.os.Build;
import android.util.Log;
import com.deathui.afterlife.Afterlife;
import java.lang.reflect.Field;
import java.util.Arrays;
import sun.misc.Unsafe;

/**
 * High FPS in games. Some games offer 90 or 120 FPS only to the phone models that they know. With the
 * toggle on, a game of the list below finds such a model in android.os.Build, inside its own process.
 * The system properties and every other app stay as they are.
 *
 * The list is the one of "Games FPS unlocker" by someone5678, which UN1CA uses too.
 */
public final class GamesHook {
    private static final String[] FIELDS = {"BRAND", "DEVICE", "MANUFACTURER", "MODEL"};

    /** The four values of FIELDS, then the games that get them. */
    private static final String[][] PHONES = {
        {"blackshark", "penrose", "blackshark", "SHARK PRS-A0",
            "com.proximabeta.mf.uamo"},
        {"POCO", "marble", "Xiaomi", "23049PCD8G",
            "com.dts.freefiremax", "com.dts.freefireth", "com.mobile.legends"},
        {"Xiaomi", "vili", "Xiaomi", "2107113SI",
            "com.ea.gp.apexlegendsmobilefps", "com.levelinfinite.hotta.gp", "com.supercell.clashofclans", "com.vng.mlbbvn"},
        {"Xiaomi", "nuwa", "Xiaomi", "2210132C",
            "com.levelinfinite.sgameGlobal", "com.tencent.tmgp.sgame"},
        {"OnePlus", "OnePlus8Pro", "OnePlus", "IN2020",
            "com.netease.lztgglobal", "com.riotgames.league.teamfighttactics", "com.riotgames.league.teamfighttacticstw",
            "com.riotgames.league.teamfighttacticsvn", "com.riotgames.league.wildrift", "com.riotgames.league.wildrifttw",
            "com.riotgames.league.wildriftvn"},
        {"OnePlus", "OnePlus9Pro", "OnePlus", "LE2123",
            "com.epicgames.fortnite", "com.epicgames.portal", "com.tencent.lolm"},
        {"asus", "AI2201", "asus", "ASUS_AI2201",
            "com.ea.gp.fifamobile", "com.gameloft.android.ANMP.GloftA9HM", "com.madfingergames.legends",
            "com.pearlabyss.blackdesertm", "com.pearlabyss.blackdesertm.gl"},
        {"asus", "AI2203_C", "asus", "ASUS_AI2203_C",
            "com.proxima.dfm"},
        {"samsung", "e3q", "samsung", "SM-S928B",
            "com.blizzard.diablo.immortal", "com.pubg.imobile", "com.pubg.krmobile", "com.rekoo.pubgm", "com.tencent.ig",
            "com.tencent.tmgp.pubgmhd", "com.vng.pubgmobile"},
        {"Lenovo", "TB-9707F", "Lenovo", "Lenovo TB-9707F",
            "com.activision.callofduty.shooter", "com.garena.game.codm", "com.tencent.tmgp.kr.codm", "com.vng.codmvn"},
    };

    private GamesHook() {}

    /** Called before the first class of the app is loaded. */
    public static void onNewApplication(Instrumentation self, ClassLoader loader, String name, Context context) {
        if (!Afterlife.isOn("games")) return;
        try {
            String game = context.getPackageName();
            for (String[] phone : PHONES) {
                if (Arrays.asList(phone).indexOf(game) < FIELDS.length) continue;
                Log.i("Afterlife", game + " finds " + phone[3] + " instead of " + Build.MODEL);
                for (int i = 0; i < FIELDS.length; i++) set(FIELDS[i], phone[i]);
                return;
            }
        } catch (Throwable e) {
            // The game still has to start.
            Log.w("Afterlife", "the phone model stays as it is", e);
        }
    }

    /** Android 17 no longer lets reflection write a constant, so this writes to its place in memory. */
    private static void set(String name, String value) throws ReflectiveOperationException {
        Field offset = Field.class.getDeclaredField("offset");
        offset.setAccessible(true);
        Unsafe.getUnsafe().putObject(Build.class, offset.getInt(Build.class.getDeclaredField(name)), value);
    }
}
