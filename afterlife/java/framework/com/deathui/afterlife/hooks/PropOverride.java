package com.deathui.afterlife.hooks;

import android.os.SystemProperties;
import com.deathui.afterlife.Afterlife;
import java.util.Map;

public final class PropOverride {
    private static volatile Map<String, String> sOverrides;

    private PropOverride() {}

    public static void init(Map<String, String> map) {
        sOverrides = map;
    }

    public static String get(String key) {
        Map<String, String> map = sOverrides;
        if (map != null) {
            String v = map.get(key);
            if (v != null) return v;
        }
        return SystemProperties.real$get(key);
    }

    public static String get(String key, String def) {
        Map<String, String> map = sOverrides;
        if (map != null) {
            String v = map.get(key);
            if (v != null) return v;
        }
        return SystemProperties.real$get(key, def);
    }

    public static java.util.HashMap<String, String> buildOverrides() {
        java.util.HashMap<String, String> m = new java.util.HashMap<>();
        if (Afterlife.isOn("asks"))
            m.put("ro.build.official.release", "false");
        if (Afterlife.isOn("users"))
            m.put("ro.build.characteristics", addTablet(
                SystemProperties.real$get("ro.build.characteristics", "")));
        if (Afterlife.isOn("knox")) {
            m.put("ro.build.type", "eng");
            m.put("ro.security.keystore.keytype", "");
        }
        return m.isEmpty() ? null : m;
    }

    private static String addTablet(String chars) {
        if (chars.contains("tablet")) return chars;
        return chars.isEmpty() ? "tablet" : chars + ",tablet";
    }
}
