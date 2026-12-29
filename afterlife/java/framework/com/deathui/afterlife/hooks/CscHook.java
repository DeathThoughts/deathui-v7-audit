package com.deathui.afterlife.hooks;

import com.deathui.afterlife.Afterlife;
import com.samsung.android.feature.SemCscFeature;

public final class CscHook {
    private CscHook() {}

    public static String get(SemCscFeature self, String key) {
        if ("CscFeature_VoiceCall_ConfigRecording".equals(key) && Afterlife.isOn("callrec"))
            return "RecordingAllowed";
        if ("CscFeature_Common_ConfigSvcProviderForUnknownNumber".equals(key) && Afterlife.isOn("callerid"))
            return "whitepages,whitepages,off";
        return self.real$get(key);
    }
}
